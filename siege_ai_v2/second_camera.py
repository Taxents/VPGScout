"""Independently read bodies, ball, field lines and radar from the registered second VOD."""
from pathlib import Path
import cv2
import numpy as np
from .pitch_first import Scene,match,distance
from .anonymous_projection import calibrate,rectify
from .field_registration import fit_lines,DEFAULT
from .peer_motion import register


def temporal_selection(candidates,live,cuts):
    """Reject recurrent overlay pixels before comparing paths, not just top peaks."""
    from collections import Counter
    from .ball_path import select
    def cell(p):return int(p[0]//3),int(p[1]//3)
    frequency=Counter(cell(p) for row in candidates.values() for p in row)
    limit=max(30,len(candidates)*.06)
    rows=[[p for p in candidates.get(i,()) if frequency[cell(p)]<limit
           and not (388<=p[0]<=572 and 416<=p[1]<=526)] for i in range(len(live))]
    return select(rows,6,live,cuts)


def shirt(image,p):
    x,y,h,_=p
    a,b=round((x-.14*h)*4/3),round((x+.14*h)*4/3)
    c,d=round((y-.77*h)*4/3),round((y-.50*h)*4/3)
    patch=image[max(0,c):d,max(0,a):b]
    if not patch.size:return [0,0,0]
    return np.median(patch.reshape(-1,3),axis=0).round().astype(int).tolist()


def capture(url,pair,shift,offset,n,heartbeat,margins=None):
    import torch
    from .adapt_temporal import crops
    from .temporal_radar import TemporalRadar
    from .pair_shapes import infer
    from . import fast_players,temporal_ball
    from .classic_radar import crop
    from .gpu_bench import guard
    guard()
    if torch.cuda.mem_get_info()[0]<2*1024**3:raise RuntimeError("Insufficient GPU space for second camera")
    net=TemporalRadar().to('cuda',memory_format=torch.channels_last).eval()
    net.load_state_dict(torch.load(Path(__file__).with_name('models')/'pair-discs-v1.pt',
                                   weights_only=True,map_location='cpu'))
    people=fast_players.load()
    ball=temporal_ball.load("cuda")
    peer={}
    data={}
    for period in pair["periods"]:
        first=round((period["start"]-offset)*6)
        start=round(period["start"]+period["delta"],3)
        seconds=int(period["end"]-period["start"])
        if not 32<=seconds<=900:raise ValueError("Invalid secondary window")
        rows=[]
        batch=[]
        observations=[]
        def flush():
            block=batch[1:-1]
            bodies=fast_players.detect(people,block)
            peaks=temporal_ball.peaks(ball,[temporal_ball.features(*batch[i:i+3]) for i in range(len(block))])
            rows.extend(infer(net,[crop(x) for x in batch],lambda:None)[1:-1])
            for im,feet,hits in zip(block,bodies,peaks,strict=True):
                # Field lines give an independent anchor when the HUD fades.
                row=rows[len(observations)]
                line=None
                if sum(max(p[2],p[3])>=185 for p in row)<12:
                    fit=fit_lines(im)
                    if fit:
                        s,o,kind,q=fit
                        line=[s,o.tolist(),kind,q]
                observations.append(([[*p,*shirt(im,p)] for p in feet],hits,line))
            del batch[:-2]
        for j,img in enumerate(crops(url,start,seconds,hz=6,preroll=True,full=True)):
            if j%96==0:heartbeat()
            if not batch:batch.append(img)
            batch.append(img)
            if len(batch)==8:flush()
        if len(batch)>1:
            batch.append(batch[-1])
            flush()
        if len(rows)!=seconds*6:raise ValueError("Incomplete secondary camera")
        aligned=register(period,rows,shift,offset)
        if not aligned or min(aligned)<0 or max(aligned)>=n or peer.keys()&aligned.keys():
            raise ValueError("Secondary clock conflict")
        peer.update(aligned)
        if margins is not None:
            margins.update(radar_edges(rows,first,shift,aligned))
        for t,groups in aligned.items():
            raw=rows[t-first]
            balls=[[int(p[0])+shift[0],int(p[1])+shift[1]] for p in raw if p[4]>=212]
            data[t]=[groups,*observations[t-first],balls[0] if len(balls)==1 else None]
        print("Secondary camera samples",len(data),flush=True)
    return peer,data


def radar_edges(rows,first,shift,aligned):
    """Keep anonymous candidates just outside clock coverage separate."""
    out={}
    for t in aligned:
        if t-1 in aligned or not first<t<first+len(rows):continue
        for i in range(t-1,max(first-1,t-25),-1):
            if i in aligned:break
            groups=[]
            for c in (3,2):
                pts=[[int(p[0])+shift[0],int(p[1])+shift[1],int(p[c])]
                     for p in rows[i-first] if p[c]>=200]
                groups.append([p for p in pts if 13<=p[0]<=210 and 10<=p[1]<=118])
            out[i]=groups
    return out


def corner_edges(rows,margins,cues):
    """A fixed kick view can precede the nearest clock reading by a few seconds.
    Require uninterrupted same-team agreement back from registered rows.
    Never import ball candidates or identities outside the clock window.
    """
    def corner(t):return any(p[0]=='corner' for p in cues.get(t,()))
    for t in sorted(rows):
        if t-1 in rows or not all(i in rows and corner(i) for i in range(t,t+4)):continue
        last=rows[t][0]
        anchors=[[p for u in range(t,t+4) for p in rows[u][0][s]] for s in (0,1)]
        for i in range(t-1,max(-1,t-25),-1):
            if i in rows or i not in margins or not corner(i):break
            current=margins[i]
            if len(current)!=2 or not all(4<=len(g)<=11 for g in current):break
            links=[len(match(g,h,2.2)) for g,h in zip(current,last)]
            wrong=sum(len(match(g,h,2.2)) for g,h in zip(current,last[::-1]))
            if min(links)<3 or sum(links)<9 or sum(links)<2*wrong:break
            # A static HUD glyph can persist for many frames. Only carry
            # positions corroborated by the synchronized setup nearby.
            kept=[[p for p in g if any(distance(p,q)<=min(12,2+1.9*(t-i)) for q in a)]
                  for g,a in zip(current,anchors)]
            if min(map(len,kept))<3 or sum(map(len,kept))<10:break
            rows[i]=[kept,[],[],None,None]
            last=current


def bound(payload,review,cues=None):
    if (payload["mid"],payload["primary"],payload["start"],payload["fps"])!=(
            review["id"],review["vod"],review["start"],6):
        raise ValueError("Wrong primary timeline")
    if not str(payload["vod"]).isdigit() or str(payload["vod"])==str(review["vod"]):
        raise ValueError("Invalid secondary source")
    rows={int(t):row for t,row in payload["rows"].items()}
    if not rows or min(rows)<0 or max(rows)>=len(review["frames"]):
        raise ValueError("Secondary observations outside primary range")
    if cues and payload.get('margins'):
        corner_edges(rows,{int(k):v for k,v in payload['margins'].items()},cues)
    return build(rows,len(review["frames"]))


def build(data,n):
    """Learn the two kits from the secondary HUD itself. Never copy a primary identity."""
    from .pixel_evidence import accept_camera
    from .solo_radar import chains
    rows=[[[],[]] for _ in range(n)]
    feet=[[[],[]] for _ in range(n)]
    live=[i in data for i in range(n)]
    cuts={i for i in data if i-1 not in data}
    scene=Scene(rows,feet,[None]*n,[None]*n,live,cuts,DEFAULT)
    colours=[[],[]]
    lines={}
    candidates={}
    bindings={}
    fits=[]
    for t,(groups,bodies,hits,line,ball) in data.items():
        candidates[t]=hits
        if line:lines[t]=(line[0],np.asarray(line[1]),line[2],line[3])
        if ball and any(i in data and data[i][-1] and distance(ball,data[i][-1])<7.4 for i in (t-1,t+1)):
            scene.radar_ball[t]=ball
        dots=[(p,s) for s,g in enumerate(groups) for p in g if p[2]>=185]
        if len(dots)<8 or not 8<=len(bodies)<=24:continue
        xy=np.array([p[:2] for p in bodies],float)
        fit=calibrate(xy,np.asarray([p[:2] for p,s in dots]),max_points=24,**DEFAULT)
        if not fit or fit["n"]<8:continue
        fits.append(fit)
        projected=rectify(xy,DEFAULT["lens"],DEFAULT["ratio"])*fit["scale"]+fit["origin"]
        for i,j in match(projected.tolist(),[p for p,s in dots],1.45):
            s=dots[j][1]
            bindings[t,i]=s
            colours[s].append(bodies[i][4:7])
    if min(map(len,colours))<80:raise ValueError("Insufficient kit evidence in second view")
    prototypes=np.array([np.median(c,axis=0) for c in colours])
    separation=np.linalg.norm(prototypes[0]-prototypes[1])
    for t,(_,bodies,*_) in data.items():
        for i,p in enumerate(bodies):
            side=bindings.get((t,i))
            if side is None:
                d=np.linalg.norm(prototypes-p[4:7],axis=1)
                if separation<45 or abs(d[0]-d[1])<25 or d.min()>.7*separation:continue
                side=int(np.argmin(d))
            feet[t][side].append([p[0],p[1],None])
    for s in (0,1):
        observations=[[p for p in data[t][0][s] if p[2]>=180] if t in data else [] for t in range(n)]
        for k,track in enumerate(chains(observations)):
            if len(track)<3:continue
            for t,p in track.items():rows[t][s].append([*p[:2],k])
    from collections import Counter
    from .anonymous_projection import refine
    stats=Counter()
    if len(fits)>=20:
        scene.model=refine(fits[:120]) or DEFAULT
    scene.camera_ball=temporal_selection(candidates,live,cuts)
    # A line solution is valid only for the lens it was computed with.
    accept_camera(scene,{},lines if scene.model==DEFAULT else {},stats)
    scene.pixels=dict(stats,bindings=len(bindings),kit_separation=round(float(separation),2),
                      model=scene.model,selected=sum(bool(p) for p in scene.camera_ball))
    return scene
