"""Cross-check one overhead colour using other live camera/radar pairs in the same frame."""
from collections import defaultdict
from statistics import median
import math


def estimate(anchors,x,y,lens=0):
    # The broadcast pans horizontally. Reject rotated, mirrored and narrow views.
    if len(anchors)<4:return
    def rectify(a,b):
        # Account for the varying scale from the far to near touchline.
        z=1+lens*(b-270)
        return 480+(a-480)/z,270+(b-270)/z
    anchors=[(*rectify(a,b),u,v) for a,b,u,v in anchors]
    x,y=rectify(x,y)
    def axis(k,threshold):
        slopes=[(p[k+2]-q[k+2])/(p[k]-q[k]) for j,p in enumerate(anchors)
                for q in anchors[:j] if abs(p[k]-q[k])>=threshold]
        if len(slopes)<2:return
        slope=median(slopes)
        if not .035<slope<.38:return
        return slope,median(p[k+2]-slope*p[k] for p in anchors)
    hx=axis(0,100)
    hy=axis(1,55)
    if not hx or not hy:return
    def project(a,b):
        return a*hx[0]+hx[1],b*hy[0]+hy[1]
    residuals=[math.dist(project(a,b),(u,v)) for a,b,u,v in anchors]
    if median(residuals)>2.5 or max(residuals)>5:return
    if not (min(a[0] for a in anchors)-140<=x<=max(a[0] for a in anchors)+140 and
            min(a[1] for a in anchors)-80<=y<=max(a[1] for a in anchors)+80):return
    u,v=project(x,y)
    if 14<=u<=208 and 11<=v<=117:
        return round(u,2),round(v,2),round(max(residuals),2)


def fit_lens(data):
    """Fit one pitch perspective from spaced, multi-player samples on this broadcast."""
    tr=data.get('tracking')
    if not tr or tr.get('opening_mode')=='triangles':return
    rows=defaultdict(dict)
    for path in data.get('camera_tracks',[]):
        k=path['symbol']
        for i,x,y,h,q in path['reads']:
            if q>=.75:rows[i][k]=(x,y)
    samples=[]
    last=-100
    for i,row in sorted(rows.items()):
        if i-last<tr['fps'] or len(row)<6:continue
        aligned=[(*row[k],u,v) for k,u,v,_,q in tr['frames'][i]['team'] if q>=.9 and k in row]
        if len(aligned)<6 or len({p[:2] for p in aligned})!=len(aligned):continue
        samples.append(aligned)
        last=i
        if len(samples)>=40:break
    if len(samples)<12:return
    def loss(lens):
        errors=[]
        for points in samples:
            for j,(x,y,u,v) in enumerate(points):
                pos=estimate(points[:j]+points[j+1:],x,y,lens)
                errors.append(min(math.dist(pos[:2],(u,v)),6) if pos else 6)
        return sum(errors)/len(errors)
    baseline=loss(0)
    error,lens=min((loss(i/10000),i/10000) for i in range(1,20,2))
    if error>2.8 or error>.9*baseline:return
    return dict(lens=lens,frames=len(samples),last=last,baseline=round(baseline,3),loss=round(error,3))


def compatible(tr,i,k,segment,point):
    """Test the nearest confident sighting on either side. Never bridge a colour change."""
    frames=tr['frames']
    checks=[]
    for step in (-1,1):
        for gap in range(1,1+int(tr['fps'])):
            j=i+step*gap
            if j<0 or j>=len(frames):break
            pts=[p for p in frames[j]['team'] if p[0]==k and p[4]>=.82]
            if not pts:continue
            if len(pts)!=1 or pts[0][3]!=segment:return []
            if math.dist(pts[0][1:3],point)>3+21*gap/tr['fps']:return []
            checks.append(j)
            break
    return checks


def locations(data,compare=False,lens=0):
    """Do not use the target's radar observation, even to select a calibration."""
    tr=data.get('tracking')
    if not tr or tr.get('opening_mode')=='triangles':return []
    names={p['symbol']:p['vpg_user_id'] for p in data.get('review_players',[]) if not p.get('tentative')}
    eligible={(p['symbol'],clip['segment']) for p in data.get('review_players',[])
              for clip in p.get('clips',[]) if clip['kind']=='camera track'}
    blocked={(i,p['symbol']) for p in data.get('disputed_tracks',[]) for i in range(p['first'],p['last']+1)}
    by_time=defaultdict(list)
    for path in data.get('camera_tracks',[]):
        k=path['symbol']
        for i,x,y,h,q in path['reads']:
            if q>=.75 and (compare or (i,k) not in blocked):
                by_time[i].append((k,x,y,path))
    output=[]
    for i,marks in sorted(by_time.items()):
        if len(marks)<5 or len({p[0] for p in marks})!=len(marks):continue
        dots=defaultdict(list)
        for k,u,v,seg,q in tr['frames'][i]['team']:dots[k].append((u,v,seg,q))
        anchors={k:(x,y,*dots[k][0][:2]) for k,x,y,p in marks if len(dots[k])==1 and dots[k][0][3]>=.9}
        if len(anchors)<4:continue
        for k,x,y,path in marks:
            if k not in names:continue
            if compare:
                if k not in anchors:continue
            else:
                if dots[k] or not path.get('checked') or (k,path['segment']) not in eligible:continue
                if not any(abs(j-i)<=tr['fps'] for j,_,_ in path['agreements']):continue
            peers=[a for a in anchors if a!=k]
            pos=estimate([anchors[a] for a in peers],x,y,lens)
            if not pos:continue
            u,v,error=pos
            row=dict(sample=i,symbol=k,track=path['segment'],vpg_user_id=names[k],point=[u,v],
                     anchors=peers,residual=error)
            if compare:
                row.update(reference=list(anchors[k][2:]),distance=round(math.dist((u,v),anchors[k][2:]),2))
            else:
                if error>3:continue
                sightings=compatible(tr,i,k,path['agreements'][0][1],(u,v))
                if not sightings:continue
                row['sightings']=sightings
                if any(math.dist((u,v),p[:2])<5 for other in dots if other!=k for p in dots[other]):continue
            output.append(row)
    return output



def attach(data):
    data.pop('projection',None)
    data['summary']['camera_locations']=0
    if not data.get('review_players'):return
    fit=fit_lens(data)
    if not fit:return
    points=locations(data,lens=fit['lens'])
    if not points:return
    data['summary']['camera_locations']=len(points)
    data['projection']=dict(fit=fit,locations=points)
    tr=data['tracking']
    slots={p['vpg_user_id']:p for p in data['review_players']}
    for r in points:
        p=slots[r['vpg_user_id']]
        p.setdefault('camera_locations',[]).append(r)
        clips=p['clips']
        if clips and clips[-1]['kind']=='camera estimate' and clips[-1]['segment']==r['track'] and clips[-1]['last']==r['sample']-1:
            clips[-1]['last']=r['sample']
            clips[-1]['samples']+=1
        else:
            clips.append(dict(kind='camera estimate',first=r['sample'],last=r['sample'],segment=r['track'],
                samples=1,vod_s=round(tr['start']+r['sample']/tr['fps'],3),
                tags=['Radar dot absent','Camera position from other colours','Excluded from statistics']))
    for p in slots.values():p['clips'].sort(key=lambda c:c['first'])

