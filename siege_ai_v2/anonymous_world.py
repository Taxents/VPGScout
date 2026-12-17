"""Anonymous pitch for two clock-aligned, opposing Clubs broadcasts."""
import math
from .radar_world import SIDES,meters,_velocity,fragments


def supported(pair,side,mid,vod,start,end):
    if (side not in (0,1) or pair.get('primary_side')!=side or pair.get('status')!='aligned'
            or pair.get('analysis_eligible') is not False or pair.get('match_id')!=mid
            or pair.get('primary')!=vod or not str(vod).isdigit()
            or pair.get('alternate')==vod or not str(pair.get('alternate','')).isdigit()
            or len(pair.get('exact',[]))!=2 or min(pair['exact'])<4):return False
    periods=pair.get('periods',[])
    windows=pair.get('passages',[])
    if len(periods)!=2 or len(windows)!=2 or periods[0]['end']>=periods[1]['start']:return False
    for p,w in zip(periods,windows):
        if not (start<=p['start']<=w['start'] and w['start']+32<=p['end']<=end
                and abs(w['alternate']-w['start']-p['delta'])<.1):return False
        tests=w.get('shape_controls') or []
        if len(tests)!=2 or not all(c['aligned']>=348 and c['aligned']>=3*max(c['delayed'],c['wrong_side']) for c in tests):
            return False
    return True


def reconstruct(data,coverage,side,mid,url,start,fps,live,cuts):
    solo=data.get('solo') or {}
    vod=data.get('vod')
    if (coverage.get('verified') is not False or not coverage.get('clock_complete')
            or data.get('tracking') or not mid or data.get('match_id')!=mid or not isinstance(vod,str)
            or url!='https://www.twitch.tv/videos/'+vod or fps!=6 or solo.get('fps')!=fps
            or solo.get('match_id')!=mid or solo.get('start')!=start
            or solo.get('layout')!='triangles' or solo.get('analysis_eligible') is not False
            or len(solo.get('frames',()))!=len(live) or len(solo.get('ball',()))!=len(live)
            or not supported(coverage.get('opposing_view',{}),side,mid,vod,start,start+len(live)/fps)):return
    from .stage3_tracker import FusedPlayer,FusedBall,TrackedWorldFrame
    boundaries=set(cuts)|set(solo.get('cuts',()))|set(((data.get('ball_timeline') or {}).get('camera') or {}).get('cuts',()))
    frames=[]
    paths={}
    gold=[]
    strong=0
    epoch=0
    for i,(groups,ok) in enumerate(zip(solo['frames'],live)):
        if not ok or i in boundaries:epoch+=1
        frames.append(TrackedWorldFrame(i,i/fps,bool(ok),0.,'paired_hud' if ok else 'unavailable',float(ok)))
        if not ok:continue
        if len(groups)!=2:return
        counts=[]
        for j,group in enumerate(groups):
            seen=set()
            for x,y,key,q in group:
                if q<145:continue
                if key in seen or not isinstance(key,int) or not 13<=x<=210 or not 10<=y<=118:return
                seen.add(key)
                paths.setdefault((epoch,side^j,key),[]).append((i,*meters(x,y)))
            if len(seen)>11:return
            counts.append(len(seen))
        strong+=int(min(counts)>=5)
        ball=solo['ball'][i]
        if ball and 13<=ball[0]<=210 and 10<=ball[1]<=118:gold.append((i,*meters(*ball),epoch))
    if strong<max(180,.60*sum(live)):return
    tid=0
    for (_,team,_),path in paths.items():
        for part in fragments(path,fps):
            if len(part)<3:continue
            tid+=1
            for j,(i,x,y) in enumerate(part):
                dest=(frames[i].home_players,frames[i].away_players)[team]
                dest.append(FusedPlayer(tid,SIDES[team],False,round(x,2),round(y,2),
                            *_velocity(part,j,fps,12),'paired_hud'))
    for j,(i,x,y,ep) in enumerate(gold):
        if any(other==ep and abs(i-t)==1 and math.hypot(x-u,y-v)<=7.5
               for t,u,v,other in gold[max(0,j-1):j+2]):
            frames[i].ball=FusedBall(round(x,2),round(y,2),0.,0.,0.,0.,None,'gold_candidate')
    if sum(min(len(f.home_players),len(f.away_players))>=5 for f in frames)<.60*sum(live):return
    return frames,boundaries

