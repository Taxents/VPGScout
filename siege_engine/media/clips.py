"""Small, silent, offline match highlights. No source footage is retained here."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from siege_engine.store import advance,write
from . import retries
from siege_engine.tracking.timeline import checksum

LIMIT=850*1024
LENGTH=9
FPS=24
LEAD=5.5


def _command(argv,pulse,timeout):
    hide=getattr(subprocess,"CREATE_NO_WINDOW",0)
    with subprocess.Popen(argv,stdin=subprocess.DEVNULL,stderr=subprocess.PIPE,stdout=subprocess.PIPE,
                          creationflags=hide) as child:
        start=time.monotonic()
        try:
            while True:
                pulse()
                try:
                    output,error=child.communicate(timeout=.35)
                except subprocess.TimeoutExpired:
                    if time.monotonic()-start>timeout:
                        raise TimeoutError("Video encoder timed out")
                    continue
                if child.returncode:
                    raise RuntimeError(f"{Path(argv[0]).stem} could not encode or read the clip")
                return output
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()


def validate(path,pulse=lambda:None):
    if not path.is_file() or not 1<=path.stat().st_size<=LIMIT:
        raise ValueError("Invalid highlight size")
    info=json.loads(_command(["ffprobe","-v","error","-protocol_whitelist","file","-count_frames",
                    "-show_entries","stream=width,height,codec_name,nb_read_frames,avg_frame_rate",
                    "-of","json",str(path)],pulse,30))
    streams=info["streams"]
    if (len(streams)!=1 or streams[0].get("codec_name")!="h264" or streams[0].get("width")!=800
            or streams[0].get("height")!=450 or streams[0].get("avg_frame_rate")!="24/1"
            or int(streams[0]["nb_read_frames"])!=LENGTH*FPS):
        raise ValueError("Incomplete highlight")
    return checksum(path),path.stat().st_size


def encode(src,offset,destination,*,pulse=lambda:None,nvenc=True):
    """Keep 5.5 seconds of build-up. Decode the exact range before cutting."""
    src=Path(src).resolve(strict=True)
    target=Path(destination)
    if not src.is_file() or offset<0 or target.suffix!=".mp4":
        raise ValueError("Invalid clip source")
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():
        return validate(target,pulse)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix="clip-") as tmp:
        path=Path(tmp)/"highlight.mp4"
        args=["ffmpeg","-v","error","-nostdin","-y","-protocol_whitelist","file",
              "-ss",f"{offset:.6f}","-i",str(src),"-map","0:v:0","-an","-sn","-dn",
              "-map_metadata","-1","-map_chapters","-1","-frames:v",str(FPS*LENGTH),
              "-vf","fps=24,scale=800:450:force_original_aspect_ratio=decrease:force_divisible_by=2,"
              "pad=800:450:(ow-iw)/2:(oh-ih)/2,setsar=1,format=yuv420p"]
        for gpu in ((True,False) if nvenc else (False,)):
            encoder=(["-c:v","h264_nvenc","-preset","p5","-rc","vbr","-cq","28"] if gpu else
                     ["-c:v","libx264","-preset","fast","-threads","3"])
            try:
                _command(args+encoder+["-b:v","520k","-maxrate","660k","-bufsize","600k","-g","48",
                                      "-movflags","+faststart",str(path)],pulse,45)
                sha,n=validate(path,pulse)
                break
            except (ValueError,RuntimeError,TimeoutError):
                if not gpu:
                    raise
        pulse()
        with path.open("rb+") as f:
            os.fsync(f.fileno())
        os.replace(path,target)
        return sha,n


@contextmanager
def _range(c,root,kind,source,mid,point,pulse):
    start=max(0.,point-LEAD)
    if kind=="twitch_vod":
        from .public_vod import recording
        with recording(source,start,LENGTH+.25,base=root/"temp",pulse=pulse) as item:
            yield item.src.path,start-item.offset_us/1e6
    elif kind=="local_file":
        if source.startswith("pair:"):
            from ..store import digest
            active=c.execute("""SELECT json_extract(r.evidence_json,'$.diagnostics.local_parts')
                     FROM match_video_runs r JOIN video_active USING(match_id,revision_sha)
                     WHERE match_id=? AND source_key=? AND source_type='local_file'""",
                     (mid,source)).fetchone()
            parts=json.loads(active[0]) if active and active[0] else []
            if (len(parts)!=2 or source!="pair:"+digest(["local-halves-v1",*[p["source"] for p in parts]])
                    or parts[0]["start_us"]!=0 or parts[0]["end_us"]!=parts[1]["start_us"]):
                raise ValueError("Unbound half recording")
            stamp=round(point*1e6)
            part=next((p for p in parts if p["start_us"]<=stamp<p["end_us"]),None)
            if not part or part["end_us"]-part["start_us"]<LENGTH*1e6:
                raise ValueError("Highlight does not fit the active half")
            source=part["source"]
            start=max(0.,min((stamp-part["start_us"])/1e6-LEAD,
                             (part["end_us"]-part["start_us"])/1e6-LENGTH))
        row=c.execute("""SELECT location,source_sha FROM vod_match_segments
                WHERE match_id=? AND source_key=? AND source_type='local_file' ORDER BY start_pts LIMIT 1""",
                (mid,source)).fetchone()
        if not row:
            raise FileNotFoundError("Local recording is no longer indexed")
        path=Path(row[0]).resolve(strict=True)
        if checksum(path)!=row[1]:
            raise ValueError("Local recording has changed")
        yield path,start
    else:
        raise ValueError("Unsupported highlight source")


def _path(root, uid, event):
    if (type(uid) is not int or uid<=0 or not isinstance(event,str) or len(event)!=32
            or any(ch not in "0123456789abcdef" for ch in event)):
        raise ValueError("Invalid highlight identity")
    relative=Path("highlights")/str(uid)/(event+".mp4")
    path=root/relative
    if path.resolve()!=path:
        raise ValueError("Redirected highlight path")
    return relative.as_posix(),path


def _recover(c,root,pulse):
    """Check selected files at startup. Never discard unknown or modified user files."""
    rows=c.execute("""SELECT vpg_user_id,event_id,local_mp4_path,sha256,bytes
        FROM player_highlights WHERE local_mp4_path IS NOT NULL""").fetchall()
    for uid,event,relative,sha,size in rows:
        pulse()
        try:
            expected,path=_path(root,uid,event)
            if (relative==expected and path.is_file() and path.stat().st_size==size
                    and 0<size<=LIMIT and checksum(path)==sha):
                continue
        except (ValueError,OSError):
            pass
        with write(c):
            count=c.execute("""UPDATE player_highlights SET local_mp4_path=NULL,sha256=NULL,bytes=NULL
                WHERE vpg_user_id=? AND event_id=? AND sha256=?""",(uid,event,sha)).rowcount
            if count:
                c.execute("DELETE FROM video_clip_cache WHERE event_id=? AND sha256=?",(event,sha))
                advance(c)


def _trim(c,root,uid,pulse):
    """Keep up to three owned files, favouring the current visible selection.

    A withdrawn clip can return immediately on undo until it is displaced.
    Only a cache receipt with an exact checksum authorizes eviction.
    """
    rows=c.execute("""SELECT k.event_id,k.local_mp4_path,k.sha256,k.bytes FROM video_clip_cache k
        JOIN video_credits a ON k.event_id=a.event_id AND a.duty='actor' AND a.vpg_user_id=?
        LEFT JOIN player_highlights h ON h.event_id=k.event_id AND h.vpg_user_id=a.vpg_user_id
        ORDER BY h.event_id IS NULL,h.priority,k.created_utc DESC,k.event_id LIMIT -1 OFFSET 3""",(uid,)).fetchall()
    for event,relative,sha,amount in rows:
        pulse()
        try:
            expected,path=_path(root,uid,event)
            if relative!=expected:
                continue
            if path.exists() and (path.stat().st_size!=amount or not 0<amount<=LIMIT or checksum(path)!=sha):
                continue
            with write(c):
                if c.execute("SELECT 1 FROM player_highlights WHERE event_id=?",(event,)).fetchone():
                    continue
                count=c.execute("DELETE FROM video_clip_cache WHERE event_id=? AND sha256=?",
                                (event,sha)).rowcount
                if count:
                    path.unlink(missing_ok=True)
        except (ValueError,OSError):
            continue


def _record(c,event,user,relative,sha,n):
    count=c.execute("""UPDATE player_highlights SET local_mp4_path=?,sha256=?,bytes=?
            WHERE vpg_user_id=? AND event_id=? AND local_mp4_path IS NULL
            AND EXISTS(SELECT 1 FROM active_video_credits x WHERE x.event_id=?
              AND x.vpg_user_id=? AND x.duty='actor')""",
            (relative,sha,n,user,event,event,user)).rowcount
    if count:
        c.execute("""INSERT INTO video_clip_cache(event_id,local_mp4_path,sha256,bytes)
            VALUES(?,?,?,?) ON CONFLICT(event_id) DO UPDATE SET
            local_mp4_path=excluded.local_mp4_path,sha256=excluded.sha256,bytes=excluded.bytes""",
            (event,relative,sha,n))
        advance(c)
    retries.clear(c,"clip",event)
    return bool(count)


def materialize(c,root,*,pulse=lambda:None,nvenc=True,limit=3,only=None,recover=False):
    """No network or encoder time under the writer. A concurrent withdrawal wins."""
    root=Path(root).resolve(strict=True)
    retries.install(c)
    if recover:
        _recover(c,root,pulse)
    sql="""SELECT h.event_id,h.vpg_user_id,h.match_id,r.source_type,r.source_key,h.detail_json
        FROM player_highlights h JOIN video_events e ON h.event_id=e.event_id
        JOIN video_active a ON e.match_id=a.match_id AND e.revision_sha=a.revision_sha
        JOIN match_video_runs r ON r.match_id=a.match_id AND r.revision_sha=a.revision_sha
        WHERE h.local_mp4_path IS NULL AND NOT EXISTS(SELECT 1 FROM studio_media_retries d
           WHERE d.kind='clip' AND d.item=h.event_id AND d.retry_utc>unixepoch())"""
    args=()
    if only is not None:
        sql+=" AND h.match_id=?"
        args=(only,)
    rows=c.execute(sql+" ORDER BY h.priority,r.played DESC,h.event_id LIMIT ?",
                   args+(max(0,min(int(limit),3)),)).fetchall()
    results=[]
    for event,user,mid,kind,source,detail in rows:
        pulse()
        try:
            relative,path=_path(root,user,event)
            proof=c.execute("SELECT sha256,bytes FROM video_clip_cache WHERE event_id=? AND local_mp4_path=?",
                            (event,relative)).fetchone()
            if path.exists() and proof and validate(path,pulse)==proof:
                sha,n=proof
                with write(c):
                    ready=_record(c,event,user,relative,sha,n)
            else:
                path.parent.mkdir(parents=True,exist_ok=True)
                # A crash can strand a file before its receipt commits. Match
                # its exact bytes to the source before attaching it to a player.
                with tempfile.TemporaryDirectory(dir=path.parent,prefix="encode-") as directory:
                    candidate=Path(directory)/"verified.mp4"
                    with _range(c,root,kind,source,mid,json.loads(detail)["time"],pulse) as (media,offset):
                        sha,n=encode(media,offset,candidate,pulse=pulse,nvenc=nvenc)
                    pulse()
                    if path.exists() and (path.stat().st_size!=n or checksum(path)!=sha):
                        raise ValueError("Unrecognized highlight file")
                    with write(c):
                        ready=_record(c,event,user,relative,sha,n)
                        if ready and not path.exists():
                            if _path(root,user,event)[1]!=path:
                                raise ValueError("Changed highlight path")
                            os.replace(candidate,path)
            if ready:
                _trim(c,root,user,pulse)
            results.append(dict(event=event,bytes=n,ready=ready))
        except InterruptedError:
            raise
        except (RuntimeError,ValueError,OSError,KeyError,TypeError) as exc:
            with write(c):
                retries.defer(c,"clip",event,type(exc).__name__)
            results.append(dict(event=event,ready=False,reason=type(exc).__name__))
    return results
