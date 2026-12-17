"""Two local recordings, one match. Each half keeps its own presentation clock.

The two files remain independent inputs. There is no temporary transcode and
no extrapolation through half time. The public timeline uses exact integer
units shared by both source clocks. File names never enter its metadata.
"""
from __future__ import annotations

from dataclasses import replace
from math import lcm
import time

import numpy as np

from ..store import digest
from ..tracking.timeline import CUT, Timeline
from ..vision.observations import Observations,status_rows

_MISSING = np.iinfo(np.int64).min
_SENSORS = ("live","cut","bodies","radar","ball","lines","markers","motion","edge_ball","cross_ball",
            "glyphs","contact_feet","keeper_marks","landing_marks","image_panels","ball_shadows")


def _board(data,ctx):
    one,two=[o.meta.get("board",{}) for _,o in data]
    split=len(data[0][1].live)
    a,b=one.get("anchors",[]),two.get("anchors",[])
    anchors=[*a,*[[i+split,v] for i,v in b]]
    changes=[*one.get("changes",[]),
             *(dict(g,timestamp_s=g["timestamp_s"]+split/6) for g in two.get("changes",[]))]
    expected="-".join(map(str,ctx["score"]))
    # The second recording must independently show the clubs and start at
    # the score confirmed in the first. Never infer a missing goal at the seam.
    teams=bool(one.get("teams_match") and two.get("teams_match") and
               one.get("scoreboard") and one["scoreboard"]==two.get("scoreboard"))
    reset=any(t.get("clock_reset",False) for t in (one,two))
    bins=len({min(8,v//600) for _,v in anchors if 0<=v<=99*60})
    live=sum(int(o.live.sum()) for _,o in data)/6.
    clock=bool(a and b and a[0][1]<=120 and 2650<=a[-1][1]<=3300 and
               2690<=b[0][1]<=2850 and b[-1][1]>=5400 and bins==9 and live>=480 and not reset)
    halftime=one.get("observed_score")
    score=(one.get("opening_score")=="0-0" and halftime is not None and
           halftime==two.get("opening_score") and two.get("observed_score")==expected and
           len(changes)==sum(ctx["score"]))
    running=[0,0]
    for g in changes:
        if g.get("team") not in ("HOME","AWAY"):
            score=False
            break
        running[int(g["team"]=="AWAY")]+=1
        score=score and g.get("score")=="-".join(map(str,running))
    return dict(anchors=anchors,changes=changes if score and clock and teams else [],
                live_seconds=round(live,1),scoreboard=one.get("scoreboard",[]) if teams else [],
                teams_match=teams,clock_reset=reset,clock_bins=bins,clock_complete=clock,
                halftime_score=halftime,observed_score=two.get("observed_score"),
                expected_score=expected,score_matches=bool(score),
                verified=bool(teams and clock),qualified=bool(teams and clock and score))


def _convert(pts,part):
    valid=pts!=_MISSING
    out=np.full_like(pts,_MISSING)
    out[valid]=(pts[valid]-part["meta"]["origin_pts"])*part["scale"]+part["base"]
    return out


def _stack(data,name):
    arrays=[getattr(o,name) for _,o in data]
    if arrays[0] is None and arrays[1] is None:
        return None
    if any(v is None for v in arrays):
        raise ValueError(f"Different {name} readers in the two recordings")
    return np.concatenate(arrays)


def assemble(data,ctx):
    """Concatenate observations only after each HUD and appearance pass has finished."""
    if len(data)!=2 or data[0][0]==data[1][0]:
        raise ValueError("Two distinct local sources are required")
    den=lcm(*(o.meta["timebase"][1] for _,o in data))
    if not 0<den<=np.iinfo(np.int64).max//3600:
        raise ValueError("Incompatible presentation clocks")
    segments=[]
    base=tick=0
    times=[]
    reads=[]
    panels=[]
    for sha,o in data:
        m=o.meta
        if (m["match_id"]!=ctx["mid"] or m["clock"]!="presentation" or m.get("vod")
                or m.get("start_us",0) or m.get("segments") or not len(o.live)):
            raise ValueError("Unbound half recording")
        num,div=m["timebase"]
        scale=num*(den//div)
        length=(m["end_pts"]-m["origin_pts"])*scale
        if (scale<=0 or length<=0 or length+base>1800*den or
                abs(6*length-den*len(o.live))*2>den):
            raise ValueError("Invalid half duration")
        part=dict(source=sha,base=base,scale=scale,tick=tick,count=len(o.live),meta=dict(m),
                  first_cut=bool(o.cut[0]),
                  start_us=(base*1_000_000+den//2)//den,end_us=((base+length)*1_000_000+den//2)//den)
        # A panel belongs to its own file and clock. Do not retain a second
        # stale copy inside the part metadata after joining.
        status=status_rows(part["meta"].pop("status",[]),len(o.live))
        panels.extend(dict(r,tick=tick+r["tick"]) for r in status)
        segments.append(part)
        times.append(_convert(o.pts,part))
        reads.extend(dict(r,tick=tick+r["tick"]) for r in o.reads)
        base+=length
        tick+=len(o.live)
    meta=dict(match_id=ctx["mid"],clock="presentation",origin_pts=0,end_pts=base,
              timebase=[1,den],segments=segments,board=_board(data,ctx),start_us=0,vod="",
              missing_pts=sum(int((o.pts==_MISSING).sum()) for _,o in data),
              peak_reserved=max(o.meta.get("peak_reserved",0) for _,o in data),
              seconds=round(sum(o.meta.get("seconds",0.) for _,o in data),4),
              timings=dict(halves=[o.meta.get("timings",{}) for _,o in data]))
    for k in ("layout","model","hud_alignment"):
        meta[k]=[o.meta.get(k) for _,o in data]
    packages={o.meta.get("vision_package") for _,o in data}
    if len(packages)!=1:
        raise ValueError("Different inference packages across halves")
    if None not in packages:
        meta["vision_package"]=packages.pop()
    vocabularies={o.meta.get("vocabulary_sha") for _,o in data}
    if len(vocabularies)!=1:
        raise ValueError("Different fixture handles across halves")
    if None not in vocabularies:
        meta["vocabulary_sha"]=vocabularies.pop()
    versions=[]
    for _,o in data:
        o._check_keeper_marks()
        o._check_landing()
        o._check_image_panels()
        o._check_shadows()
        versions.append(o.meta.get("keeper_marks",{}).get("aperture"))
    if versions[0]!=versions[1]:
        raise ValueError("Different goal-area image readers across halves")
    if versions[0] is not None:
        meta["keeper_marks"]={"aperture":versions[0]}
    if data[0][1].landing_marks is not None:
        meta["landing_marks"]={"reader":data[0][1].meta["landing_marks"]["reader"]}
    if data[0][1].image_panels is not None:
        meta["image_panels"]={"reader":data[0][1].meta["image_panels"]["reader"]}
    if data[0][1].ball_shadows is not None:
        meta["ball_shadows"]={"reader":data[0][1].meta["ball_shadows"]["reader"]}
    if panels:
        meta["status"]=panels
    out=Observations(meta=meta,pts=np.concatenate(times),reads=reads,
                     **{k:_stack(data,k) for k in _SENSORS})
    out.cut[segments[1]["tick"]]=True
    out.seal_keeper_marks()
    out.seal_landing()
    out.seal_image_panels()
    out.seal_shadows()
    return out


def _part(obs,part):
    start=part["tick"]
    stop=start+part["count"]
    pts=obs.pts[5*start:5*stop].copy()
    ok=pts!=_MISSING
    pts[ok]=(pts[ok]-part["base"])//part["scale"]+part["meta"]["origin_pts"]
    def section(k):
        a=getattr(obs,k)
        if a is None:
            return None
        return a[start*5:stop*5] if k in ("ball","cross_ball","contact_feet") else a[start:stop]
    reads=[dict(r,tick=r["tick"]-start) for r in obs.reads if start<=r["tick"]<stop]
    meta=part["meta"].copy()
    panels=[dict(r,tick=r["tick"]-start) for r in obs.meta.get("status",()) if start<=r["tick"]<stop]
    if panels:
        meta["status"]=status_rows(panels,stop-start)
    recording=Observations(meta=meta,pts=pts,reads=reads,
                           **{k:section(k) for k in _SENSORS})
    if start and "first_cut" in part:
        # A forced half-time boundary is not part of the second file's clock.
        recording.cut=recording.cut.copy()
        recording.cut[0]=part["first_cut"]
    recording._check_keeper_marks()
    recording._check_landing()
    recording._check_image_panels()
    recording._check_shadows()
    return recording


def _flip(track):
    """Reorder the second half only after both source orientations have passed."""
    order=np.r_[11:22,0:11,22]
    for name in ("source","xy","sigma"):
        setattr(track,name,getattr(track,name)[:,order])
    m=track.disputes
    track.disputes=((m&2047)<<11)|((m>>11)&2047)|(m&np.uint32(0xffc00000))
    track.repairs=[[int(order[j]),*row] for j,*row in track.repairs]
    return order


def solve_pair(obs,ctx,source,check):
    """Solve both halves independently, including orientation and identity."""
    from ..tracking.revision import reconstruct
    from ..tracking.corner_sites import joined as joined_corners
    from ..tracking.corner_audit import joined as joined_conflicts
    from ..scouting.recognition import bind
    segments=obs.meta["segments"]
    if len(segments)!=2 or digest(["local-halves-v1",*[p["source"] for p in segments]])!=source:
        raise ValueError("The pair no longer matches its input sources")
    pieces=[]
    timings=[]
    recognition=0.
    for part in segments:
        data=_part(obs,part)
        track,details=reconstruct(data,part["source"],pulse=check)
        timings.append(details)
        at=time.monotonic()
        side,labels,evidence=bind(track,data,ctx)
        recognition+=time.monotonic()-at
        pieces.append((track,side,labels,evidence))
        check()
    sides=[row[1] for row in pieces]
    winner=sides[0] if all(s in (0,1) for s in sides) else None
    cues=[]
    repairs=[]
    absent=[]
    hud=[]
    resets=[]
    metrics=[]
    for (track,side,labels,_),part in zip(pieces,segments,strict=True):
        offset=part["tick"]
        if winner is not None:
            order=_flip(track) if side!=winner else np.arange(23)
            cues.extend(replace(c,tick=c.tick+offset,slot=int(order[c.slot])) for c in labels)
        repairs.extend([j,a+offset,b+offset,l+offset if l>=0 else l,r+offset if r>=0 else r,k]
                       for j,a,b,l,r,k in track.repairs)
        absent.extend(t+offset for t in track.meta.get("absent_pts",()))
        hud.extend([t+offset for t in row] for row in track.meta.get("misregistered_hud",()))
        resets.extend([t+offset for t in row] for row in track.meta.get("formation_resets",()))
        metrics.extend([a+offset,b+offset,*params]
                       for a,b,*params in track.meta.get("pitch_metric",()))
    parts=[{k:p[k] for k in ("source","start_us","end_us","tick","count","scale","base")}
           for p in segments]
    for p,s in zip(parts,segments,strict=True):
        p.update(timebase=s["meta"]["timebase"],origin_pts=s["meta"]["origin_pts"])
    meta=dict(pieces[0][0].meta,timebase=obs.meta["timebase"],origin_pts=0,
              absent_pts=absent,media=source,formation_resets=resets,misregistered_hud=hud,
              pose_ticks=sum(t.meta["pose_ticks"] for t,*_ in pieces),local_parts=parts)
    corners=joined_corners(pieces,segments)
    if corners:
        meta["corner_setups"]=corners
    else:
        meta.pop("corner_setups",None)
    conflicts=joined_conflicts(pieces,segments)
    if conflicts:
        meta["corner_conflicts"]=conflicts
    else:
        meta.pop("corner_conflicts",None)
    if metrics:
        # Only the player order can reverse after the break. Each camera
        # calibration remains in its own physical pitch coordinate system.
        meta.update(pitch_metric=metrics,pitch_layout=[t.meta.get("pitch_layout") for t,*_ in pieces])
    for k in ("input_ticks","field_pose_anchors","optical_constraints"):
        meta.pop(k,None)
    pts=np.concatenate([_convert(t.pts,p) for (t,*_),p in zip(pieces,segments,strict=True)])
    joined=Timeline(meta=meta,pts=pts,repairs=repairs,
                    **{k:np.concatenate([getattr(t,k) for t,*_ in pieces])
                       for k in ("flags","source","xy","camera","sigma","z","disputes")})
    if any(getattr(t,"yaw",None) is not None for t,*_ in pieces):
        joined.yaw=np.concatenate([t.yaw if getattr(t,"yaw",None) is not None
                                   else np.zeros(len(t.pts),np.float32) for t,*_ in pieces])
    joined.flags[segments[1]["tick"]]|=CUT
    audit=dict(orientations=sides,bound=len(cues),halves=[p[3] for p in pieces])
    return joined.validate(),dict(halves=timings),winner,cues,audit,recognition
