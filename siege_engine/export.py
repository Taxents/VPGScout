"""Explicit, shareable offline fixture snapshot. Never includes video, paths,
identity history, usernames of withheld participants or unpublished predictions.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import tempfile
import zipfile

import numpy as np

from .store import canonical,context,version
from .tracking.timeline import Timeline,CAMERA_OK
from .tracking.geometry import footprint


def _bytes(v,dtype):
    return base64.b64encode(np.ascontiguousarray(v,dtype=dtype).tobytes()).decode("ascii")


def _active(c,mid,expected,*,original=False):
    row=c.execute("""SELECT revision_sha,timeline_path,timeline_sha,roster_sha FROM video_active
        JOIN match_video_runs USING(match_id,revision_sha) WHERE match_id=? AND status='PUBLISHED'""",
        (mid,)).fetchone()
    if not row or row[0]!=expected or len(expected)!=64 or any(x not in "0123456789abcdef" for x in expected):
        raise ValueError("This fixture changed")
    ctx=context(c,mid)
    if row[3]!=ctx["sha"] or row[1]!=f"timelines/{mid}/{expected}.npz":
        raise ValueError("Lineup has changed")
    from .replay import lookup
    playback=None if original else lookup(c,mid,expected,row[2])
    if playback:
        return ctx,*playback
    return ctx,row[1],row[2]


@contextmanager
def _read(c):
    if c.in_transaction:
        raise RuntimeError("Export requires an idle connection")
    c.execute("BEGIN")
    try:
        yield
    finally:
        c.rollback()


def _events(c,ctx,revision):
    mid=ctx["mid"]
    names={r[0]:r[1] for r in ctx["roster"]}
    values={}
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='view' AND name='active_video_values'").fetchone():
        for key,uid,duty,xg,xa,xt in c.execute("""SELECT event_id,vpg_user_id,duty,xg,xa,xt
                FROM active_video_values WHERE match_id=? AND revision_sha=?""",(mid,revision)):
            values[key,uid,duty]={k:v for k,v in (("xG",xg),("xA",xa),("Net xT",xt))
                                  if v is not None and np.isfinite(v)}
    links={}
    for key,uid,duty,slot,cue,lo,hi in c.execute("""SELECT event_id,vpg_user_id,duty,slot,cue_tick,
        json_extract(proof_json,'$.identity_start'),json_extract(proof_json,'$.identity_end')
        FROM active_video_credits WHERE match_id=? AND revision_sha=? AND event_type<>'control'
        ORDER BY event_id,duty<>'actor',duty,vpg_user_id""",
        (mid,revision)):
        if uid not in names or cue is None or cue<0 or not 0<=slot<22:
            continue
        # A legacy tracklet may cover multiple occupants. The only safe
        # point to highlight without an assignment span is the cue itself.
        if lo is None and hi is None:
            lo,hi=cue,cue+1
        if type(lo) is int and type(hi) is int and 0<=lo<hi:
            links.setdefault(key,[]).append([names[uid],duty,slot,lo,hi,
                                              values.get((key,uid,duty),{}),cue])
    return [[start,end,clock,side,kind,outcome,links.get(key,[])]
        for key,start,end,clock,side,kind,outcome in c.execute("""SELECT event_id,tick_start,tick_end,
          clock_sec,side,event_type,outcome FROM video_events
          WHERE match_id=? AND revision_sha=? AND event_type<>'control'
          ORDER BY tick_start,tick_end,event_id""",(mid,revision))]


def standalone(c,root,mid,revision):
    root=Path(root).resolve(strict=True)
    with _read(c):
        ctx,relative,expected=_active(c,mid,revision)
        _,baseline,baseline_sha=_active(c,mid,revision,original=True)
        generation=version(c)
        orientation=c.execute("""SELECT json_extract(evidence_json,'$.orientation') FROM match_video_runs
            WHERE match_id=? AND revision_sha=?""",(mid,revision)).fetchone()[0]
        if orientation not in (0,1):
            raise ValueError("Unconfirmed team orientation")
        events=_events(c,ctx,revision)
    def read_track(name,sha):
        timeline=root/name
        if timeline.resolve(strict=True)!=timeline:
            raise ValueError("Invalid timeline path")
        track=Timeline.load(timeline,sha)
        if track.meta["match_id"]!=mid:
            raise ValueError("Timeline mismatch")
        return track
    try:
        x=read_track(relative,expected)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        if relative==baseline:
            raise
        x=read_track(baseline,baseline_sha)
    # Keep one self-contained immutable snapshot. The player name exists
    # only on its credited events, never as a fixture-long slot label.
    events=[e for e in events if 0<=e[0]<=e[1]<len(x.flags)]
    for e in events:
        e[6]=[p for p in e[6] if p[4]<=len(x.flags) and p[6]<len(x.flags)]
    corners=np.full((len(x.flags),4,2),np.nan,dtype="<f4")
    poses=x.pose()
    for t in np.flatnonzero((x.flags & CAMERA_OK)!=0):
        xy=footprint(poses[t])
        if len(xy)==4:
            corners[t]=xy
    payload=dict(mid=mid,orientation=orientation,date=ctx["date"],teams=ctx["teams"],score=ctx["score"],
        time=_bytes(x.time-x.time[0],"<f8"),flags=_bytes(x.flags,"u1"),count=len(x.flags),
        xy=_bytes(np.rint(np.nan_to_num(x.xy)*200),"<i2"),
        source=_bytes(x.source,"u1"),height=_bytes(x.z,"<f4"),
        camera=_bytes(corners,"<f4"),dispute=_bytes(x.disputes,"<u4"),events=events)
    if "local_parts" in x.meta:
        second=x.meta["local_parts"][1]
        payload.update(split=second["tick"],splitSeconds=second["start_us"]/1e6,
                       firstSeconds=float(x.time[0]))
    safe=canonical(payload).replace("<",r"\u003c").replace(">",r"\u003e").replace("&",r"\u0026")
    page=Path(__file__).with_name("standalone.html").read_text(encoding="utf-8")
    page=page.replace("/*STUDIO_DATA*/",safe).encode("utf-8")
    digest=hashlib.sha256(page).hexdigest()
    directory=root/"exports"
    directory.mkdir(exist_ok=True)
    if directory.resolve()!=directory:
        raise ValueError("Invalid export location")
    target=directory/f"fixture-{mid}-{digest[:12]}.html"
    fd,tmp=tempfile.mkstemp(dir=directory,suffix=".part")
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(page)
            stream.flush()
            os.fsync(stream.fileno())
        # Serialize just the final rename against a concurrent withdrawal.
        c.execute("BEGIN IMMEDIATE")
        try:
            _active(c,mid,revision)
            if version(c)!=generation:
                raise ValueError("Library changed while exporting")
            if target.is_symlink() or (target.exists() and hashlib.sha256(target.read_bytes()).hexdigest()!=digest):
                raise FileExistsError("Export file name in use")
            if not target.exists():
                os.replace(tmp,target)
            c.commit()
        except BaseException:
            c.rollback()
            raise
    finally:
        Path(tmp).unlink(missing_ok=True)
    return dict(file=str(target),bytes=len(page),sha256=digest,events=len(events))
