"""Corroborate an obscured radar reveal using independently located overhead markers."""
from collections import Counter
from math import dist
from statistics import median


def project(anchors,point):
    """Fit the same broadcast axes as camera_tracks, withholding the player under test."""
    if len(anchors)<5:return
    def axis(d,min_gap):
        slopes=[(a[d+2]-b[d+2])/(a[d]-b[d]) for n,a in enumerate(anchors)
                for b in anchors[:n] if abs(a[d]-b[d])>=min_gap]
        if len(slopes)<3:return
        scale=median(slopes)
        if not .035<scale<.38:return
        return scale,median(p[d+2]-scale*p[d] for p in anchors)
    hx=axis(0,100)
    hy=axis(1,55)
    if not hx or not hy:return
    def convert(x,y):return [hx[0]*x+hx[1],hy[0]*y+hy[1]]
    # Avoid extrapolating beyond the shape visible on the camera.
    for d in (0,1):
        if not min(p[d] for p in anchors)<=point[d]<=max(p[d] for p in anchors):return
    errors=[dist(convert(x,y),(u,v)) for x,y,u,v in anchors]
    if median(errors)>3 or max(errors)>10 or sum(e<=4 for e in errors)<5:return
    return convert(*point)


def verify(tr,paths,detail,cuts):
    """One sharp opening dot is insufficient on its own. Check each independent source."""
    if not tr or tr.get('opening_mode')!='rings' or not tr.get('weak_reveals'):return []
    frames=tr['frames']
    fps=tr['fps']
    breaks=set(cuts)|set(detail.get('cuts',()))
    start=round((tr['opening_s']-tr['start'])*fps)
    result=[]
    for k,i,x,y,q in tr['weak_reveals']:
        slots=[s for s in tr['slots'] if s.get('symbol')==k]
        if len(slots)!=1 or not start<=i<start+3*fps:continue
        slot=slots[0]
        if (slot.get('clear')!=1 or q<.94 or slot['margin']<6 or slot['reads']<4
                or dist(slot['point'],(x,y))>9):continue
        # The very next observed ball must be covering this colour. A competing
        # dot at the same spot or a switch to another camera invalidates the link.
        for j in range(i+1,min(len(frames),i+1+int(.55*fps))):
            ball=frames[j].get('ball')
            if not ball or dist(ball,(x,y))>5:continue
            if any(p[0]==k or dist(p[1:3],ball)<6 for p in frames[j]['team']):continue
            candidates=[p for p in paths if p['symbol']==k and j in p['contacts']]
            if len(candidates)!=1:continue
            track=candidates[0]
            if track['conflicts'] or len(track['contacts'])<2:continue
            reading=next((r for r in track['reads'] if r[0]==j and r[-1]>=.8),None)
            if not reading:continue
            # Repeated camera contact under the same colour must coincide with
            # the real ball, never just the active-player selection indicator.
            if detail['contact_points'][j]!=reading[1:4] or not detail['ball'][j]:continue
            if detail['contacts'][j]!=('HOME','AWAY')[tr['side']] or j in detail.get('supplemental',[]):continue
            strong={s['symbol'] for s in tr['slots'] if s.get('clear',0)>=2 and s.get('symbol')}
            radar={p[0]:p[1:3] for p in frames[j]['team'] if p[4]>=.9 and p[0] in strong}
            # Fit using same-frame observations, including transient bodies near
            # the camera edge. These anchors never become player tracks.
            marks=[m for m in detail.get('body_marks',[]) if m[0]==j and m[1]==detail['contacts'][j]
                   and m[3]>=.65]
            ids=Counter(m[2] for m in marks)
            peaks=Counter(tuple(m[-2:]) for m in marks)
            anchors=[(u,v,*radar[s]) for _,_,s,_,u,v,h,mx,my in marks
                     if s in radar and s!=k and ids[s]==peaks[mx,my]==1]
            xy=project(anchors,reading[1:3])
            if not xy or dist(xy,ball)>3.5:continue
            # Require the radar identity to emerge again at the same location.
            end=min(len(frames),j+1+int(1.6*fps))
            returns=[(t,p) for t in range(j+1,end) for p in frames[t]['team'] if p[0]==k and p[4]>=.9]
            if len(returns)<3:continue
            seen=returns[:3]
            a,first=seen[0]
            b=seen[-1][0]
            if (a-j>fps or b-a>.55*fps or len({p[3] for t,p in seen})!=1
                    or dist(first[1:3],ball)>8 or any(dist(p[1:3],ball)>12 for t,p in seen)):continue
            if any(t in breaks or not detail['live'][t] for t in range(start+1,b+1)):continue
            result.append(dict(symbol=k,role=slot['role'],reveal=i,contact=j,track=track['segment'],
                anchors=len(anchors),error=round(dist(xy,ball),2),returns=[t for t,p in seen]))
            break
    return result
