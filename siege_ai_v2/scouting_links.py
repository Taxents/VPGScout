"""Match exact nameplate observations to isolated bodies and local track fragments."""
from collections import Counter,defaultdict
import gzip
import json
from math import hypot,dist
from .scouting_contacts import measurement_files,body_pixels
from .scouting_actions import DIRECT,SIDES,boundary


def observation_root(source,revision):
    root=source.parent.parent/"scouting-observations"/revision
    pointer=root/"active.txt"
    if pointer.exists():
        name=pointer.read_text(encoding="ascii")
        if len(name)!=64 or any(c not in "0123456789abcdef" for c in name):
            raise ValueError("invalid name reader pointer")
        return root/name
    return root


def blocks(source,revision):
    return sorted(observation_root(source,revision).glob("*.json"))


def associate(f,model,bodies,hit):
    if (boundary(f) or f.get("supplemental_pose") or not f.get("camera_pose") or any(len(f[k])!=11 for k in SIDES)
            or hit["score"]<.8):
        return
    result=geometry(f,model,bodies,hit)
    if result:
        return dict(result,uid=hit["uid"],score=hit["score"])


def geometry(f,model,bodies,hit):
    if (boundary(f) or f.get("supplemental_pose") or not f.get("camera_pose")
            or any(len(f[k])!=11 for k in SIDES)):
        return
    # Nameplates remain above the head. Exclude ambiguous projections at a crossing.
    ranked=sorted((hypot(1.35*(p[0]-hit["x"]),p[1]-p[2]-19-hit["y"]),p)
                  for p in bodies if p[3]>=.56)
    if not ranked or ranked[0][0]>15 or (len(ranked)>1 and ranked[1][0]<ranked[0][0]+11):
        return
    cost,body=ranked[0]
    points=body_pixels(f,model)
    matches=sorted((dist(body[:2],p),k) for k,p in enumerate(points))
    error,k=matches[0]
    if error>min(17,body[2]*.5) or matches[1][0]<error+11 or f[SIDES[k//11]][k%11][3] not in DIRECT:
        return
    return dict(tick=hit["tick"],slot=k,shirt=body[4:],
                error=round(error,1),offset=round(cost,1))


def shirt_samples(meta,rows,base):
    """Train side appearance only on isolated bodies, without nameplate labels."""
    for t in range(base//5,(base+len(rows))//5,4):
        f=meta["frames"][t]
        if boundary(f) or f.get("supplemental_pose") or not f.get("camera_pose") or any(len(f[k])!=11 for k in SIDES):
            continue
        points=body_pixels(f,meta["projection_model"])
        bodies=rows[5*t+2-t%2-base][3]
        for body in bodies:
            if body[3]<.78:
                continue
            matches=sorted((dist(body[:2],p),k) for k,p in enumerate(points))
            e,k=matches[0]
            if e>10 or matches[1][0]<35 or f[SIDES[k//11]][k%11][3] not in DIRECT:
                continue
            if any(p is not body and dist(body[:2],p[:2])<32 for p in bodies):
                continue
            yield [t,k//11,*body[4:]]


def check_shirts(samples,observations):
    """Use only other time blocks to flag a contradiction. Never infer a name from kit."""
    import numpy as np
    from .kit_neighbours import Shirts
    result=[]
    x=np.asarray(samples,float).reshape(-1,5)
    if not len(x):
        return []
    for block in sorted(set(r["tick"]//360 for r in observations)):
        train=x[(x[:,0]<block*360-18)|(x[:,0]>=(block+1)*360+18)]
        if any((train[:,1]==s).sum()<40 for s in (0,1)):
            continue
        subset=[r for r in observations if r["tick"]//360==block]
        kits=np.array([np.median(train[train[:,1]==s,2:],axis=0) for s in (0,1)])
        pred=Shirts(train).predict(np.asarray([r["shirt"] for r in subset],float),kits)
        for r,side in zip(subset,pred):
            result.append(dict(r,kit=int(side)))
    return result


def groups(spans,observations,clubs):
    """Reject single reads, temporal collisions, conflicting names and reused slots."""
    evidence=defaultdict(list)
    for hit in observations:
        evidence[hit["slot"]].append(hit)
    intervals=[]
    for a,b,slot in spans:
        rows=[r for r in evidence[slot] if a<=r["tick"]<b]
        if len({r["uid"] for r in rows})!=1:
            continue
        uid=rows[0]["uid"]
        if uid not in clubs:
            continue
        ticks=sorted({r["tick"] for r in rows})
        runs=[]
        for t in ticks:
            if not runs or t-runs[-1][-1]>6:
                runs.append([])
            runs[-1].append(t)
        for run in runs:
            if len(run)<3 or run[-1]-run[0]<3:
                continue
            kits=[r["kit"] for r in rows if r["tick"] in run]
            if any(s==1-slot//11 for s in kits) or kits.count(slot//11)<2:
                continue
            intervals.append(dict(uid=uid,start=run[0],end=run[-1]+1,slot=slot,ticks=run,
                max_error=max(r["error"] for r in rows if r["tick"] in run)))
    clean=[r for r in intervals if not any(r is not p and r["uid"]==p["uid"]
            and r["start"]<p["end"] and p["start"]<r["end"] for p in intervals)]
    # Infer orientation by independent participants. Never use a player's own
    # reads to decide whether that player is on the expected side.
    votes=defaultdict(set)
    for r in clean:
        votes[r["uid"]].add(clubs[r["uid"]]^(r["slot"]//11))
    result=[]
    for r in clean:
        side=clubs[r["uid"]]^(r["slot"]//11)
        others=Counter(next(iter(v)) for uid,v in votes.items() if uid!=r["uid"] and len(v)==1)
        if len(votes[r["uid"]])==1 and others[side]>=2 and others[side]>=4*others[1-side]:
            result.append(dict(r,confirming_participants=others[side]))
    return sorted(result,key=lambda r:r["start"])


def link(source,meta,revision,players,match,spans):
    paths=blocks(source,revision)
    if not paths:
        return None
    frames=meta["frames"]
    clubs={p["uid"]:(match["home_team"],match["away_team"]).index(p["club"]) for p in players}
    files=measurement_files(source,meta)
    if not files:
        return None
    grouped=defaultdict(list)
    reads=[]
    fingerprints=set()
    covered=0
    for path in paths:
        data=json.loads(path.read_bytes())
        spec=data["spec"]
        first=int(path.stem)
        end=min(first+180,len(frames))
        if (spec["revision"]!=revision or spec["fixture"]!=meta["id"] or spec["first"]!=first
                or spec["end"]!=end or first%180 or first<0 or first>=len(frames)):
            raise ValueError("invalid nameplate block")
        fingerprints.add(spec["reader"])
        covered+=end-first
        for hit in data["hits"]:
            t=hit["tick"]
            if not first<=t<end or hit["uid"] not in clubs:
                raise ValueError("stale nameplate evidence")
            i=t*5+2-t%2
            if i<len(frames)//6*30:
                grouped[i//1800].append((i%1800,hit))
                reads.append(hit)
    if len(fingerprints)!=1:
        raise ValueError("mixed nameplate readers")
    observations=[]
    training=[]
    from . import scouting_continuity as continuity
    controller={int(p.stem):p for p in continuity.sources(source,revision)}
    markers=[]
    for block,path in enumerate(files[1:]):
        items=grouped[block]
        raw=path.read_bytes()
        rows=json.loads(gzip.decompress(raw))
        if block*360 in controller:
            markers.extend(continuity.observations(controller[block*360],revision,block,raw,rows,meta))
        training.extend(shirt_samples(meta,rows,block*1800))
        for i,hit in items:
            item=associate(frames[hit["tick"]],meta["projection_model"],rows[i][3],hit)
            if item:
                observations.append(item)
    checked=check_shirts(training,observations)
    anchors=groups(spans,checked,clubs)
    classified=check_shirts(training,markers)
    context=continuity.extend(spans,classified,anchors,checked)
    diagnostic=held_out(spans,classified,checked,clubs)
    from .scouting_marker_identity import infer,crosscheck
    raw_marks=[m for path in controller.values() for m in json.loads(path.read_bytes())["marks"]]
    proposed=infer(spans,classified,raw_marks,reads,clubs,anchors) if (
        len(controller)==len(files)-1 and covered==len(frames)) else []
    comparison=crosscheck(spans,classified,raw_marks,reads,clubs,checked) if proposed else {}
    proposed=[r for r in proposed if comparison.get(r["uid"],{}).get("agreed",0)>0
              and not comparison[r["uid"]].get("disagreed")]
    return dict(samples=covered,complete=covered==len(frames),observations=len(observations),
                conflicts=sum(r["kit"]==1-r["slot"]//11 for r in checked),
                controller_blocks=len(controller),controller_observations=len(classified),
                context=context,diagnostic=diagnostic,intervals=anchors,controller_leads=proposed,
                comparison=comparison,publication=False)


def held_out(spans,markers,checked,clubs):
    """Withhold contiguous two-second OCR blocks before assignment and side voting."""
    from .scouting_continuity import extend
    results=Counter()
    for fold in range(5):
        test=[r for r in checked if (r["tick"]//12)%5==fold and r["kit"]==r["slot"]//11]
        train=[r for r in checked if (r["tick"]//12)%5!=fold]
        guesses=extend(spans,markers,groups(spans,train,clubs),train)
        seen=set()
        for r in test:
            key=r["tick"]//12,r["slot"],r["uid"]
            if key in seen:
                continue
            match=[g for g in guesses if g["slot"]==r["slot"] and g["start"]<=r["tick"]<g["end"]]
            if not match:
                continue
            seen.add(key)
            results["agreed" if match[0]["uid"]==r["uid"] else "disagreed"]+=1
        results["eligible"]+=len({(r["tick"]//12,r["slot"],r["uid"]) for r in test})
    return dict(results)
