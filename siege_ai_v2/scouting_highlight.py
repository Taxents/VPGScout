"""On-demand, bounded, silent highlights. No video or URL is written to disk."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import threading
from urllib.parse import urlparse

from .scouting_audit import reader
from .scouting_focus import TITLES
from .scouting_summary import load
from .scouting_withdrawals import active
from .source_alignment import seek

FPS=24
SECONDS=9
MAX_BYTES=16*1024*1024
MAX_FRAME=256*1024


def selected(database,uid,mid,at,key):
    """Check all three pins again when playback starts, including withdrawals."""
    path=database.parent/"scouting-dossiers"/"observations.json"
    if path.stat().st_size>64*1024*1024:
        raise ValueError("invalid index")
    raw=path.read_bytes()
    signature,body=raw.split(b"\n",1)
    if sha256(body).hexdigest().encode()!=signature:
        raise ValueError("invalid index")
    document=json.loads(body)
    clips=document["players"][str(uid)]["clips"]
    if document["schema"]!=1 or not 1<=len(clips)<=3:
        raise ValueError("invalid selection")
    matches=[p for p in clips if (p["mid"],p["at"],p["key"])==(mid,at,key)]
    if len(matches)!=1 or uid in active(database,mid):
        raise ValueError("not a current player highlight")
    clip=matches[0]
    root=database.parent/"scouting-evidence"/str(mid)
    record=json.loads((root/"refresh.json").read_bytes())
    if record["key"]!=key or record["fixture"]!=mid or record.get("staging_only"):
        raise ValueError("stale highlight")
    report=load(root,record)
    actor=report["players"][str(uid)]
    if actor.get("withdrawn") or report["fps"]!=6:
        raise ValueError("unavailable player")
    events=[e for e in actor["focus"]["major"] if e["at"]==at and e["kind"]==clip["kind"]]
    if (len(events)!=1 or events[0]["title"]!=TITLES[clip["kind"]]
            or events[0]["slot"]//11^report["orientation"]!=actor["side"]
            or not any(e[3]==events[0]["slot"] and e[4]==at and e[8]==0 and e[7]==events[0]["cue"]
                       for e in actor["focus"]["events"])):
        raise ValueError("missing action")
    with closing(reader(database)) as c:
        f=c.execute("""SELECT home_team,away_team,home_score,away_score,league_slug,date(kickoff_utc)
                     FROM fixtures WHERE match_id=? AND is_forfeit=0 AND status='complete'""",(mid,)).fetchone()
        if (not f or list(f[:2])!=[t["name"] for t in report["clubs"]] or list(f[2:4])!=report["score"]
                or f[4]!=clip["league"] or f[5]!=report["date"]):
            raise ValueError("changed fixture")
        rows=c.execute("""SELECT vpg_user_id,team_name,position,username FROM player_matches
                    WHERE match_id=? AND is_forfeit=0""",(mid,)).fetchall()
        roster={(int(u),f[p["side"]],p["role"],p["name"]) for u,p in report["players"].items()}
        if len(rows)!=22 or len(roster)!=22 or set(map(tuple,rows))!=roster:
            raise ValueError("changed lineup")
    vod=str(report["vod"])
    if not vod.isascii() or not vod.isdecimal() or not 5<=len(vod)<=15 or vod!=clip["vod"]:
        raise ValueError("invalid source")
    return vod,max(report["start"],report["start"]+at/6-5.5)


def frames(stream):
    """Split the encoder's JPEG stream while bounding partial and total bytes."""
    pending=bytearray()
    size=0
    count=0
    while True:
        block=stream.read(32768)
        if not block:
            break
        size+=len(block)
        if size>MAX_BYTES:
            raise ValueError("oversized highlight")
        pending.extend(block)
        while (end:=pending.find(b"\xff\xd9"))>=0:
            end+=2
            count+=1
            if count>FPS*SECONDS or end>MAX_FRAME or not pending.startswith(b"\xff\xd8"):
                raise ValueError("invalid frame")
            yield bytes(pending[:end])
            del pending[:end]
        if len(pending)>MAX_FRAME:
            raise ValueError("oversized frame")
    if pending or count!=FPS*SECONDS:
        raise ValueError("incomplete highlight")


def render(url,start,stream,guard):
    from .hls_streamer import find_ffmpeg_exe
    if urlparse(url).scheme!="https":
        raise ValueError("invalid stream")
    begin,filters=seek(start,FPS)
    args=[find_ffmpeg_exe(),"-hide_banner","-nostdin","-loglevel","error","-rw_timeout","12000000",
          "-ss",str(begin),"-threads","2","-i",url,"-an","-sn","-map_metadata","-1",
          "-filter_threads","1","-vf",filters+",scale=800:450","-frames:v",str(FPS*SECONDS),
          "-vcodec","mjpeg","-threads","1","-q:v","5","-f","image2pipe","pipe:1"]
    guard()
    with subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        timeout=threading.Timer(30.,proc.kill)
        timeout.daemon=True
        timeout.start()
        try:
            for n,frame in enumerate(frames(proc.stdout)):
                if n%FPS==0:
                    guard()
                stream.write(struct.pack("<I",len(frame)))
                stream.write(frame)
            if proc.wait(timeout=5):
                raise OSError("source unavailable")
        finally:
            timeout.cancel()
            if proc.poll() is None:
                proc.kill()


def play(database,uid,mid,at,key,stream):
    from .hls_streamer import resolve_twitch_hls_url,is_fc27_running
    def guard():
        if is_fc27_running():
            raise InterruptedError("game guard")
    guard()
    vod,start=selected(database,uid,mid,at,key)
    url,_=resolve_twitch_hls_url(vod,480)
    render(url,start,stream,guard)
    if selected(database,uid,mid,at,key)!=(vod,start):
        raise ValueError("changed highlight")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",type=Path,required=True)
    parser.add_argument("uid",type=int)
    parser.add_argument("mid",type=int)
    parser.add_argument("at",type=int)
    parser.add_argument("key")
    args=parser.parse_args()
    try:
        play(args.db,args.uid,args.mid,args.at,args.key,sys.stdout.buffer)
    except InterruptedError:
        raise SystemExit(75)
    except (OSError,ValueError,TypeError,KeyError,IndexError,RuntimeError,subprocess.SubprocessError):
        raise SystemExit(1)
