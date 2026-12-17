"""Confirm penalties with a front camera, pitch end, run-up and score.

The penalty taker does not have to be the streamer. Scale changes as
the camera zooms in. The release time is inferred from the last view
of the ball on the mark, before a local approach and its departure.
"""
from math import dist
import numpy as np
from .recovery_routes import encode
from .recovery_gameplay import dots
from .scouting_actions import xy


def proposals(fs,extra,panel,peaks):
    if not extra or not panel:return
    for (lo,hi,read,score),observed in zip(extra["spec"]["windows"],extra["values"],strict=True):
        if not (0<=lo<hi<=len(fs) and hi-lo==len(observed)):raise ValueError("unbound penalty scan")
        bars=[[i,*panel["rows"][i]["goal"][:3]] for i in range(lo,hi) if panel["rows"][i].get("goal")]
        start=next((i for i in range(lo,hi) if fs[i]["live"]),None)
        if start is None or start>lo+15:continue
        markers=[]
        for t in range(lo,hi):
            sides=dots(peaks[t])
            pts=[xy(p) for side in sides for p in side]
            # Occupation of the two marks, goals, and each defensive third.
            evidence=[int(any(dist((x,34),p)<3.25 for p in pts)) for x in (0,11,94,105)]
            markers.append([*[len(s) for s in sides],*evidence,
                sum(x<28.5 for x,y in pts),sum(x>76.5 for x,y in pts)])
        yield dict(kind="front_kick",first=start,last=hi-1,begin=lo,
                   score_read=read,display=score,bars=bars,observed=observed,markers=markers)


def departure(observed):
    fixed={}
    for i,(body,objects) in enumerate(observed):
        if not (0<=body<=105 and len(objects)<=6):raise ValueError("unbound ball appearance")
        candidates=[(v,w,h) for u,v,w,h,n,s in objects if abs(u-640)<=3.5 and 397<v<598
                    and 9<=w<=35 and 9<=h<=37 and .66<=w/h<=1.4 and n>.47*w*h and s>=110]
        if len(candidates)==1:fixed[i]=candidates[0]
    possible=[]
    for i,(y,w,h) in fixed.items():
        if not 10<=i<len(observed)-6:continue
        # The ball moves up in the image. No subsequent point on the
        # original spot is allowed, including an approaching boot.
        if any(j in fixed and fixed[j][0]>=y-11 for j in range(i+1,i+7)):continue
        pre=[j for j in range(i-9,i+1) if j in fixed]
        if len(pre)<8 or max(abs(fixed[j][0]-fixed[k][0])/(j-k) for k,j in zip(pre,pre[1:]))>13:continue
        if not (min(observed[j][0] for j in range(i-1,i+3))<=24 and
                max(observed[j][0] for j in range(i-7,i-2))>=53):continue
        if not any(abs(u-640)<19 and 335<v<y-20 and 7<=a<=34 and 6<=b<=34 and s>=100
                   for j in (i+1,i+2) for u,v,a,b,n,s in observed[j][1]):continue
        possible.append(i)
    if len(possible)!=1:return
    return possible[0],fixed


def solve(fs,proof):
    from .recovery_restart import clear
    a,lo,hi=proof["first"],proof["begin"],proof["last"]+1
    read=proof["score_read"]
    views=proof["observed"]
    if not (0<=lo<=a<hi<=len(fs) and 16<=hi-lo<=177 and len(views)==hi-lo
            and hi-1<=read<len(fs) and len(proof["markers"])==len(views)):
        return
    call=departure(views)
    if not call:return
    k,fixed=call
    release=lo+k
    if not (a+10<=release<=read-3 and read-release<=65 and
            (a==0 or fs[a].get("cut") or not fs[a-1]["live"])):return
    if not clear(fs,a,release+3) or any(f.get("camera_pose") for f in fs[a:release+1]):return
    marked=[j for j in fixed if a<=lo+j<=release]
    if len(marked)<max(11,(release-a+1)*.70):return
    if len(proof["bars"])<12:return
    bars={t:(l,r,y) for t,l,r,y in proof["bars"] if lo<=t<=release and
          182<r-l<550 and abs(l+r-1280)<=30 and 110<=y<=350}
    aligned=[j for j in marked if lo+j in bars and
             .45<(fixed[j][0]-bars[lo+j][2])/(bars[lo+j][1]-bars[lo+j][0])<.80]
    if len(aligned)<9:return
    # The pitch camera before the incident and the concentration of
    # independent HUD markers must both identify the same end.
    previous=[v["camera_pose"][0] for v in fs[max(0,a-125):a] if v.get("camera_pose")][-5:]
    if len(previous)<3:return
    arr=np.asarray(proof["markers"])
    if arr.shape!=(hi-lo,8) or np.any(arr<0) or np.any(arr>56):raise ValueError("invalid marker population")
    fields=arr[a-lo:k+1]
    viable=[]
    for sign,keeper,mark,group in ((-1,2,3,6),(1,5,4,7)):
        if sign*(np.median(previous)-52.5)<25:continue
        if (fields[:,keeper].sum()>=6 and fields[:,mark].sum()>=6 and
                (fields[:,group]>=9).sum()>=5 and fields[:,group].sum()>fields[:,13-group].sum()*1.5):
            viable.append(sign)
    if len(viable)!=1:return
    side=viable[0]
    # The side HUD may fade gradually. Require both teams before, and
    # sustained loss of both after the independently observed strike.
    sizes=arr[:,:2].sum(axis=1)
    if min(np.median(arr[k-6:k+1,:2],axis=0))<2 or np.median(sizes[k-6:k+1])<7:return
    fade=next((j for j in range(k+2,min(len(sizes)-3,k+10)) if np.max(sizes[j:j+4])<=3),None)
    if fade is None:return
    end=release+3
    while (end+1<len(fs) and fs[end+1]["live"] and not fs[end+1].get("cut") and end<read+65
           and fs[end+1]["ball"][2]==7 and not fs[end+1].get("camera_pose")):end+=1
    if not clear(fs,a,end):return
    point=[11. if side<0 else 94.,34.]
    path={t:[*encode(point),6] for t in range(a,release+1)}
    phases={t:"penalty_setup" for t in path}
    for t in range(release+1,end+1):
        alpha=min(1.,(t-release)/3.)
        path[t]=[*encode((point[0]+side*11*alpha,34.)),6 if alpha<1 else 7]
        phases[t]="penalty_kick" if t<=release+3 else "post_goal"
    return dict(path=path,phases=phases,summary=dict(kind="penalty",start=a,held=release,
                support=len(marked),end=end+1,location=point,resolution="goal region",display=proof["display"],
                score_read=read,fade=lo+fade,front_camera=True))
