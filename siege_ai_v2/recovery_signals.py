"""One source pass for pitch markers, overhead text, controller geometry and low-opacity radar."""
import argparse
from contextlib import closing
from hashlib import sha256
import gzip
import json
from pathlib import Path
import sqlite3

import cv2
import numpy as np
from .scouting_audit import DB,reader
from .scouting_name_scan import (guard,source_frames,resolve_twitch_hls_url,lookup_table,
                                  install,lookup,vpg_get,roster)
from .scouting_contacts import measurement_files
from .scouting_controller_scan import frame_marks
from .recovery_ctc import read
from .pitch_cues import cues


def encode(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()


def digest(value):
    return sha256(encode(value)).hexdigest()


def lineup(db,meta):
    with closing(reader(db)) as c:
        home,away=c.execute("SELECT home_team,away_team FROM fixtures WHERE match_id=? AND status='complete' AND is_forfeit=0",
                            (meta["id"],)).fetchone() or (None,None)
        players=roster(c,meta["id"],(home,away))
    if (not home or not away or home==away or len(players)!=22 or
        sum(p["side"]==0 for p in players)!=11):
        raise ValueError("unverified fixture lineup")
    return players


def lexicon(db,meta):
    people=lineup(db,meta)
    with closing(reader(db)) as c,closing(sqlite3.connect(":memory:")) as tmp:
        c.backup(tmp)
        install(tmp)
        handles=lookup(tmp,people,vpg_get,guard,budget_s=32)
    return lookup_table(people,handles),len(handles)


def source_id(meta):
    vod=str(meta["vod"])
    if (not vod.isascii() or not vod.isdigit() or type(meta["id"])!=int or meta["id"]<=0 or
            meta["fps"]!=6 or not 0<=meta["start"]<864000):
        raise ValueError("invalid source")
    return dict(vod=vod,fixture=meta["id"],start=meta["start"],fps=6,count=len(meta["frames"]))


def location(db,meta):
    return db.parent/"scouting-signals"/digest(source_id(meta))


def version():
    return sha256(b"".join(Path(__file__).with_name(k).read_bytes() for k in (
        "recovery_ctc.py","scouting_nameplates.py","pitch_cues.py","overhead.py",
        "recovery_radar.py","scouting_controller_scan.py","scouting_name_scan.py",
        "source_alignment.py","state_capture.py"))).hexdigest()


def active(db,meta):
    base=location(db,meta)
    path=base/"active.txt"
    if not path.is_file():return
    key=path.read_text(encoding="ascii")
    if len(key)!=64 or any(c not in "0123456789abcdef" for c in key):
        raise ValueError("bad signal pointer")
    folder=base/key
    manifest=json.loads((folder/"manifest.json").read_bytes())
    if (manifest["spec"]["source"]!=source_id(meta) or digest(manifest["spec"])!=key
            or manifest["spec"]["lineup"]!=digest(lineup(db,meta))):
        raise ValueError("signals belong to another fixture or roster")
    return folder,manifest


def load(db,meta,include_radar=False,*,source=None):
    selected=active(db,meta)
    if not selected:return None
    folder,manifest=selected
    spec=manifest["spec"]
    if source is not None:
        files=measurement_files(source,meta)[1:]
        if not files or spec["camera"]!=[sha256(p.read_bytes()).hexdigest() for p in files]:
            raise ValueError("signals require the original camera observations")
    participants={p["uid"] for p in lineup(db,meta)}
    result=dict(spec=spec,focus=[],marks=[],pitch={},radar=[],repairs={})
    for i in range(0,len(meta["frames"])//6*6,360):
        raw=(folder/f"{i:06d}.json.gz").read_bytes()
        if sha256(raw).hexdigest()!=manifest["blocks"][str(i)]:
            raise ValueError("damaged signals")
        block=json.loads(gzip.decompress(raw))
        end=min(i+360,len(meta["frames"])//6*6)
        if block["index"]!=[folder.name,i,end]:
            raise ValueError("wrong signal window")
        if block.get("repair"):
            repair=block["repair"]
            if len(repair)!=120 or any(len(row)!=5 for row in repair):
                raise ValueError("wrong camera replacement")
            result["repairs"][i]=repair
        for r in block["focus"]:
            if not (type(r["tick"])==int and i<=r["tick"]<end and 0<=r["x"]<960
                    and 0<=r["y"]<540 and 0<=r["q"]<=1 and type(r["conflict"])==bool
                    and all(v is None or type(v)==int and v in participants
                            for v in (r["exact"],r["candidate"]))
                    and (r["exact"] is None or r["q"]>=.8)
                    and np.isfinite([r["relative"],r["margin"]]).all()):
                raise ValueError("bad focus record")
            result["focus"].append(r)
        for mark in block["marks"]:
            t,k,c,q,x,y=mark
            if not (type(t)==type(k)==int and i<=t<end and 0<=k<256
                    and c in (1,*range(4,15)) and 0<=q<=1 and 0<=x<960 and 0<=y<540):
                raise ValueError("bad controller record")
            result["marks"].append(mark)
        for t,items in block["pitch"].items():
            if not i<=int(t)<end or any(len(r)!=6 or r[0] not in
                    ("cross","corner","orange","lime","yellow") or not np.isfinite(r[1:]).all()
                    for r in items):
                raise ValueError("bad pitch observations")
            result["pitch"][int(t)]=items
        if include_radar:
            if len(block["radar"])!=end-i:raise ValueError("radar window incomplete")
            for a in block["radar"]:
                row=np.asarray(a)
                if len(a)>56 or len(a) and (row.shape!=(len(a),13) or row.dtype.kind not in "iu"
                                             or row.min()<0 or row.max()>255):
                    raise ValueError("bad radar record")
                result["radar"].append(np.asarray(a,np.uint8).reshape(-1,13))
    result["checksum"]=digest(manifest)
    return result


def collect(db,source,meta,weights=None,refresh=False,*,overlap=None):
    from .scouting_block_reader import Reader,bounds
    from .recovery_screen import save as save_screen,version as screen_version
    from . import scouting_instruments as instruments
    from . import scouting_caption_store as labels
    guard()
    cv2.setNumThreads(1)
    if weights:
        import torch
        torch.set_num_threads(2)
    version_id=version()
    camera=measurement_files(source,meta)[1:]
    total=len(meta["frames"])//6*6
    if not camera or len(camera)!=(total+359)//360:
        raise ValueError("missing camera source")
    spec=dict(schema=1,source=source_id(meta),lineup=digest(lineup(db,meta)),reader=version_id,
              weights=sha256(weights.read_bytes()).hexdigest() if weights else None,
              camera=[sha256(p.read_bytes()).hexdigest() for p in camera])
    registered=meta.get("source_screen") or {}
    if registered.get("hud_adapter"):
        spec["hud_adapter"]=[registered["hud_adapter"],registered["hud_reader"]]
    cached=active(db,meta)
    if cached and not refresh and all(cached[1]["spec"].get(k)==v for k,v in spec.items()):
        try:
            load(db,meta,weights is not None,source=source)
            return cached[0]
        except (ValueError,OSError,KeyError):
            pass
    table,n=overlap.bind(spec) if overlap is not None else lexicon(db,meta)
    if not table:raise ValueError("fixture has no eligible handles")
    spec.update(handles=n,table=digest(table))
    base=location(db,meta)
    folder=base/digest(spec)
    folder.mkdir(exist_ok=True,parents=True)
    stats={}
    screens=[]
    viewer_key=screen_version()
    panels=[]
    panel_key=instruments.version()
    label_key=labels.version()
    batches=[]
    reader=url=None
    for i,file in enumerate(camera):
        guard()
        start=i*360
        end=min(start+360,total)
        path=folder/f"{start:06d}.json.gz"
        index=[folder.name,start,end]
        if path.exists() and not refresh:
            try:
                raw=path.read_bytes()
                block=json.loads(gzip.decompress(raw))
                if (block["index"]==index and
                        (not cached or cached[0]!=folder or cached[1]["blocks"][str(start)]==sha256(raw).hexdigest())):
                    if block.get("viewer")==viewer_key:
                        screens.append((start,end,block["screen"]))
                    if block.get("panel_version")==panel_key:
                        panels.append((start,end,block["panel"]))
                    stats[str(start)]=sha256(raw).hexdigest()
                    continue
            except (ValueError,OSError,KeyError,EOFError):
                pass
        raw=file.read_bytes()
        if sha256(raw).hexdigest()!=spec["camera"][i]:raise ValueError("camera changed")
        if overlap is not None:
            payload,extra,palette=overlap.blocks.pop(start)
        else:
            if reader is None:
                url,_=resolve_twitch_hls_url(str(meta["vod"]),prefer_height=720)
                reader=Reader(meta,table,weights)
            rows=json.loads(gzip.decompress(raw))
            left,right=bounds(start,end,total,weights is not None)
            inputs=source_frames(url,meta["start"]+left/6,right-left)
            payload,extra,palette=reader.block(rows,start,end,inputs)
        focus=payload["focus"]
        batches.append((start,end,extra,palette))
        screens.append((start,end,payload["screen"]))
        panels.append((start,end,payload["panel"]))
        payload=dict(index=index,**payload,viewer=viewer_key,panel_version=panel_key)
        raw=gzip.compress(encode(payload),compresslevel=2,mtime=0)
        tmp=path.with_suffix(".partial")
        tmp.write_bytes(raw)
        tmp.replace(path)
        stats[str(start)]=sha256(raw).hexdigest()
        print(meta["id"],end,total,len(focus),sum(bool(r["exact"]) for r in focus),
              sum(bool(r["candidate"]) for r in focus),flush=True)
    guard()
    if version()!=version_id or digest(lineup(db,meta))!=spec["lineup"]:
        raise ValueError("reader or roster changed during collection")
    if len(screens)==len(camera) and screen_version()==viewer_key:save_screen(db,meta,screens)
    board=None
    if len(panels)==len(camera) and instruments.version()==panel_key:board=instruments.save(db,meta,panels)
    if board and len(batches)==len(camera) and labels.version()==label_key:
        # A fresh import already visits every source image. Emit the optional
        # colour and label measurements alongside it to avoid a second decode.
        # A partially cached import can use the independently resumable pass.
        source_hash=digest(dict(spec=spec,blocks=stats))
        destination=labels.folder(db,meta,dict(checksum=source_hash))
        bound=dict(reader=label_key,signals=source_hash,table=spec["table"],board=board["checksum"])
        target=destination/digest(bound)
        target.mkdir(exist_ok=True,parents=True)
        checksums={}
        for a,b,extra,colours in batches:
            guard()
            payload=dict(index=[target.name,a,b],readings=extra,colours=colours)
            raw=gzip.compress(encode(payload),compresslevel=2,mtime=0)
            dest=target/f"{a:06d}.json.gz"
            temp=dest.with_suffix(".partial")
            temp.write_bytes(raw)
            temp.replace(dest)
            checksums[str(a)]=sha256(raw).hexdigest()
        temp=target/"manifest.partial"
        temp.write_bytes(encode(dict(spec=bound,blocks=checksums)))
        temp.replace(target/"manifest.json")
        temp=destination/"active.partial"
        temp.write_text(target.name,encoding="ascii")
        temp.replace(destination/"active.txt")
    tmp=folder/"manifest.partial"
    tmp.write_bytes(encode(dict(spec=spec,blocks=stats)))
    tmp.replace(folder/"manifest.json")
    tmp=base/"active.partial"
    tmp.write_text(folder.name,encoding="ascii")
    tmp.replace(base/"active.txt")
    return folder


if __name__=="__main__":
    from .recovery_benchmark import sources,read as timeline
    parser=argparse.ArgumentParser()
    parser.add_argument("fixtures",nargs="*",type=int)
    args=parser.parse_args()
    for path in sources():
        data,_=timeline(path)
        if args.fixtures and data["id"] not in args.fixtures:continue
        print(collect(DB,path,data),flush=True)
