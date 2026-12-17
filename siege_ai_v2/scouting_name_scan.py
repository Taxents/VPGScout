"""Resume disjoint overhead OCR blocks. Retain only fixture-scoped matches and geometry."""
import hashlib
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
import cv2
import numpy as np
from .scouting_audit import TRIALS,reader,DB
from .scouting_nameplates import read,lookup_table,key
from .hls_streamer import find_ffmpeg_exe,resolve_twitch_hls_url,is_fc27_running
from .lobby import roster
from .vpg_handles import lookup,install
from .auto_queue import vpg_get


def guard():
    if is_fc27_running():
        raise InterruptedError("game guard")


def source_frames(url,start,n):
    from .source_alignment import seek
    begin,filters=seek(start,6)
    cmd=[find_ffmpeg_exe(),"-nostdin","-loglevel","error","-rw_timeout","15000000",
         "-ss",str(begin),"-threads","2","-i",url,"-an","-filter_threads","1",
         "-vf",filters+",scale=1280:720","-frames:v",str(n),"-pix_fmt","bgr24","-f","rawvideo","pipe:1"]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        try:
            for i in range(n):
                if i%24==0:
                    guard()
                raw=proc.stdout.read(1280*720*3)
                if len(raw)!=1280*720*3:
                    raise IOError(f"incomplete stream at {start}+{i}/6")
                yield np.frombuffer(raw,np.uint8).reshape(720,1280,3)
            if proc.wait(timeout=10):
                raise IOError("source failed")
        finally:
            if proc.poll() is None:
                proc.kill()


def reader_version():
    return hashlib.sha256(Path(__file__).with_name("scouting_nameplates.py").read_bytes()
                          +Path(__file__).read_bytes()).hexdigest()


def run(source,database=DB,combined=False):
    from rapidocr_onnxruntime import RapidOCR
    guard()
    cv2.setNumThreads(1)
    raw=(source/"timeline.json").read_bytes()
    meta=json.loads(raw)
    revision=hashlib.sha256(raw).hexdigest()
    if revision!=json.loads((source/"manifest.json").read_bytes())["revision"] or meta["fps"]!=6:
        raise ValueError("unbound source")
    mid=meta["id"]
    folder=source.parent.parent/"scouting-observations"/revision
    folder.mkdir(parents=True,exist_ok=True)
    with closing(reader(database)) as db,closing(sqlite3.connect(":memory:")) as copy:
        db.backup(copy)
        install(copy)
        clubs=tuple(copy.execute("SELECT home_team,away_team FROM fixtures WHERE match_id=?",(mid,)).fetchone())
        players=roster(copy,mid,clubs)
        if len(players)!=22:
            raise ValueError("incomplete lineup")
        handles=lookup(copy,players,vpg_get,guard,budget_s=24)
    table=lookup_table(players,handles)
    version=reader_version()
    fingerprint=hashlib.sha256(json.dumps(table,sort_keys=True).encode()+version.encode()).hexdigest()
    dynamic="scouting_provenance" in meta
    if dynamic:
        if not table:
            raise ValueError("no fixture name candidates")
        folder=folder/fingerprint
        folder.mkdir(exist_ok=True)
    ocr=url=None
    total=len(meta["frames"])
    if combined:
        from .scouting_controller_scan import block,frame_marks,save_marks
        from .scouting_contacts import measurement_files
        files=measurement_files(source,meta)[1:]
        controllers=source.parent.parent/"scouting-controllers"/revision
        pending=None
    for lo in range(0,total,180):
        guard()
        if combined and lo%360==0:
            pending=None
        end=min(total,lo+180)
        target=folder/f"{lo:06d}.json"
        spec=dict(revision=revision,fixture=mid,first=lo,end=end,reader=fingerprint)
        if dynamic:
            spec["version"]=version
        if target.is_file():
            try:
                cached=json.loads(target.read_bytes())
                if cached["spec"]==spec and isinstance(cached["hits"],list):
                    continue
            except (ValueError,TypeError,KeyError):
                pass
        if url is None:
            ocr=RapidOCR(use_angle_cls=False,intra_op_num_threads=2,inter_op_num_threads=1)
            url,_=resolve_twitch_hls_url(str(meta["vod"]),prefer_height=720)
        if combined:
            first=lo-lo%360
            if lo==first:
                dest=controllers/f"{first:06d}.json"
                if not dest.exists() and first//360<len(files):
                    rows,controller_spec=block(files[first//360].read_bytes(),first,revision)
                    pending=[]
        def usable():
            for i,frame in enumerate(source_frames(url,meta["start"]+lo/6,end-lo),lo):
                if meta["frames"][i]["live"]:
                    if combined and pending is not None and i<controller_spec["end"]:
                        pending.extend(frame_marks(rows,i-first,i,frame))
                    yield frame
                else:
                    yield np.zeros_like(frame)
        reads=read(usable(),ocr,lo,table if dynamic else None)
        hits=[dict(tick=t,x=x,y=y,uid=table[key(tag)],score=round(q,4))
              for t,x,y,tag,q in reads if q>=.8 and key(tag) in table]
        temp=target.with_suffix(".partial")
        temp.write_text(json.dumps(dict(spec=spec,reads=len(reads),hits=hits)),encoding="utf8")
        temp.replace(target)
        if combined and pending is not None and end>=controller_spec["end"]:
            save_marks(dest,controller_spec,pending)
            pending=None
        print(source.name,end,total,len(reads),len(hits),flush=True)
    if dynamic:
        guard()
        pointer=folder.parent/"active.partial"
        pointer.write_text(fingerprint,encoding="ascii")
        pointer.replace(folder.parent/"active.txt")


if __name__=="__main__":
    try:
        for name in sys.argv[1:]:
            run(TRIALS/name)
    except InterruptedError:
        raise SystemExit(75)
