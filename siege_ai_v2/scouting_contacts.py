"""Source-frame evidence for team transitions. Never infer touches from playback substeps."""
from collections import Counter
import gzip
import json
from math import dist
from .scouting_actions import DIRECT, SIDES, xy, position, boundary


def measurement_files(source, meta):
    folder=measurement_folder(source)
    header=folder/"source.json"
    if not header.is_file() or not meta.get("persistent_slots"):
        return []
    count=len(meta["frames"])//6*30
    spec=dict(vod=str(meta["vod"]),start=meta["start"],hz=30,count=count,version=1)
    if json.loads(header.read_bytes())!=spec:
        raise ValueError("unbound source measurements")
    return [header]+[folder/f"{i:06d}.json.gz" for i in range(0,count,1800)]


def measurement_folder(source):
    local=source/"measurements"
    if source.parent.parent.name=="scouting-reconstructions":
        return source.parent/"measurements"
    if source.parent.parent.name=="scouting-intake" and (source.parent/"source.json").is_file():
        return source.parent/"measurements"
    legacy=source.parent.parent/"state-lab-20261213"/source.name
    return legacy if not local.exists() and (legacy/"source.json").is_file() else local


def project(pose,model,point):
    x,y,s=pose[:3]
    v=(point[1]-y)*model["ratio"]/(s*68/106)
    w=1-model["lens"]*v
    if w<.1:
        return (-10000,-10000)
    return 480+(point[0]-x)/(s*105/194*w),270+v/w


def body_pixel(f, model, slot):
    """Reproject each body through the registration that produced its feet.

    The ball solver refines camera_pose with optical flow and pan constraints
    after the pitch detections were converted with transform. Substituting
    the refined pose for that inverse moves shirts onto neighbouring players.
    """
    pose=f["camera_pose"]
    fit=f.get("transform")
    if fit and f[SIDES[slot//11]][slot%11][3]==4:
        scale,origin=fit[:2]
        pose=(*xy(origin),scale)
    return project(pose,model,position(f,slot))


def body_pixels(f,model):
    return [body_pixel(f,model,k) for k in range(22)]


def mix(a,b,r):
    return [x+(y-x)*r for x,y in zip(a,b)]


def inspect(frames,model,i,row):
    # The source reader associates 6 Hz centres with source frames 5t+2.
    t,sub=divmod(i-2,5)
    if t<0 or t+int(bool(sub))>=len(frames):
        return
    f=frames[t]
    g=frames[t+1] if sub else f
    if sub and g.get("cut"):
        return
    for v in (f,g):
        if (boundary(v) or v.get("supplemental_pose") or not v.get("camera_pose") or not v.get("ball") or v["ball"][2]==7
            or any(len(v[k])!=11 for k in SIDES) or (v.get("flight3d") or {}).get("z",0)>.45):
            return
    r=sub/5
    pose=mix(f["camera_pose"],g["camera_pose"],r)
    expected=project(pose,model,mix(xy(f["ball"]),xy(g["ball"]),r))
    peaks=sorted((dist(p[:2],expected),p) for p in row[1] if p[2]>=.65)
    if not peaks or peaks[0][0]>26 or (len(peaks)>1 and peaks[1][0]<peaks[0][0]+8):
        return
    ball=peaks[0][1][:2]
    if i%2:
        return (ball,None)
    boots=sorted((dist(p[:2],ball)/p[2],p) for p in row[3] or [] if p[3]>=.6 and p[2]>10)
    if not boots or boots[0][0]>.46 or (len(boots)>1 and boots[1][0]<boots[0][0]+.22):
        return (ball,None)
    body=boots[0][1]
    # Bodies are measured at 15 Hz. On odd 6 Hz ticks the sampled body is
    # one source frame earlier than the ball. Interpolate in the image using
    # the real sample times (alternating four and six source frames).
    pts=body_pixels(f,model)
    if sub:
        phase=(sub+t%2)/(4+2*(t%2))
        pts=[mix(a,b,phase) for a,b in zip(pts,body_pixels(g,model))]
    matches=sorted((dist(body[:2],p),k) for k,p in enumerate(pts))
    delta,slot=matches[0]
    if delta>min(19,.52*body[2]) or matches[1][0]<delta+9:
        return (ball,None)
    if any(v[SIDES[slot//11]][slot%11][3] not in DIRECT or slot in v.get("track_dispute",())
           for v in (f,g)):
        return (ball,None)
    return (ball,slot)


def endpoint(trace, slot, a, b):
    # Require two separate body observations close together, including one
    # outside the exact 6 Hz sampling grid. Store the closest observed pair.
    hits=[i for i in range(a,b) if trace.get(i) and trace[i][1]==slot]
    return [[x,y] for x,y in zip(hits,hits[1:]) if y-x<=4 and
            not any(trace.get(t) and trace[t][1] not in (slot,None) for t in range(x+1,y))]


def transitions(actions,trace):
    spells=actions["spells"]
    results=[]
    for left,right in zip(spells,spells[1:]):
        if left["segment"]!=right["segment"] or left["slot"]//11==right["slot"]//11:
            continue
        a,b=(left["end"]-1)*5+2,right["start"]*5+2
        if b-a>75:
            continue
        before=endpoint(trace,left["slot"],max(left["start"]*5+2,a-15),a+1)
        after=endpoint(trace,right["slot"],b,min(right["end"]*5+2,b+16))
        entry=dict(start=left["start"],end=left["end"],slot=left["slot"],target=right["slot"],
                   received=right["start"],review_end=right["end"],prior=left["outcome"],
                   departure=before[-1] if before else None,arrival=after[0] if after else None)
        first,last=(before[-1][-1] if before else a),(after[0][0] if after else b)
        visible=[t for t in range(first,last+1) if trace.get(t)]
        others=Counter(trace[i][1] for i in visible if trace[i][1] not in (None,left["slot"],right["slot"]))
        gap=max(y-x-1 for x,y in zip([first-1]+visible,visible+[last+1]))
        discontinuity=any(dist(trace[x][0],trace[y][0])>32*(y-x) for x,y in zip(visible,visible[1:]))
        if not before or not after:
            reason="unconfirmed endpoint"
        elif others:
            reason="another body near the ball"
        elif discontinuity:
            reason="conflicting ball detections"
        elif gap>4 or len(visible)<.6*(last-first+1):
            reason="insufficient ball visibility"
        else:
            reason="both endpoints supported"
        results.append(dict(entry,reason=reason,visible=len(visible),total=last-first+1,
                            gap=gap,other_slots=sorted(others)))
    return results


def source_spells(trace,frames,excluded):
    """Derive contact runs directly from 15 Hz feet, independently of coarse spells."""
    blocked=set(excluded)
    segments=[]
    segment=0
    for t,f in enumerate(frames):
        if t in blocked or boundary(f) or f.get("cut"):
            segment+=1
        segments.append(None if t in blocked or boundary(f) else segment)
    runs=[]
    for i,hit in sorted(trace.items()):
        if not hit or hit[1] is None:
            continue
        t,sub=divmod(i-2,5)
        if t<0 or t+int(bool(sub))>=len(segments) or segments[t] is None:
            continue
        if sub and segments[t]!=segments[t+1]:
            continue
        slot=hit[1]
        if (not runs or runs[-1]["segment"]!=segments[t] or runs[-1]["slot"]!=slot
                or i-runs[-1]["hits"][-1]>4):
            runs.append(dict(slot=slot,segment=segments[t],hits=[]))
        runs[-1]["hits"].append(i)
    return [s for s in runs if len(s["hits"])>=4 and s["hits"][-1]-s["hits"][0]>=8]


def source_changes(trace,frames,excluded=()):
    spells=source_spells(trace,frames,excluded)
    results=[]
    for left,right in zip(spells,spells[1:]):
        if left["slot"]//11==right["slot"]//11 or left["segment"]!=right["segment"]:
            continue
        a,b=left["hits"][-1],right["hits"][0]
        if b-a>75:
            continue
        seen=[i for i in range(a,b+1) if trace.get(i)]
        gap=max(y-x-1 for x,y in zip(seen,seen[1:]))
        if gap>4 or len(seen)<.6*(b-a+1):
            continue
        if any(trace[i][1] not in (left["slot"],right["slot"],None) for i in seen):
            continue
        if any(dist(trace[x][0],trace[y][0])>32*(y-x) for x,y in zip(seen,seen[1:])):
            continue
        results.append(dict(slot=left["slot"],target=right["slot"],start=(left["hits"][0]-2)/5,
                            review_end=(right["hits"][-1]-2)/5+1,release=(a-2)/5,received=(b-2)/5,
                            departure=left["hits"],arrival=right["hits"],visible=len(seen),total=b-a+1))
    return results


def analyse(source,meta,actions,excluded=(),*,rows=None,return_trace=False):
    files=measurement_files(source,meta)
    if not files and rows is None:
        return (None,{}) if return_trace else None
    frames=meta["frames"]
    trace={}
    if rows is not None and len(rows)!=len(frames)//6*30:
        raise ValueError("incomplete source samples")
    blocks=(json.loads(gzip.decompress(path.read_bytes())) for path in files[1:]) if rows is None else (
        rows[j:j+1800] for j in range(0,len(rows),1800))
    for j,block in enumerate(blocks):
        base=1800*j
        if len(block)!=min(1800,len(frames)//6*30-base):
            raise ValueError("incomplete source block")
        for offset,row in enumerate(block):
            trace[base+offset]=inspect(frames,meta["projection_model"],base+offset,row)
    checks=transitions(actions,trace)
    changes=source_changes(trace,frames,excluded)
    for change in changes:
        # A sustained run may confirm the same exchange later than a brief
        # near-foot observation. Do not count those as different changes.
        pair=[c for c in checks if (c["slot"],c["target"])==(change["slot"],change["target"])
              and c["end"]-1<=change["received"] and c["received"]>=change["release"]]
        if len(pair)==1:
            pair[0]["sustained"]=change
        else:
            checks.append(dict(change,end=change["release"]+1,reason="sustained source runs",
                               prior="unresolved",sustained=change))
    result=sorted(checks,key=lambda c:c["start"])
    return (result,trace) if return_trace else result
