"""Cross-broadcast position audit for the anonymous 1664581 camera reconstruction."""
from collections import Counter
import json
import numpy as np
from .baseline import LAB,save
from .check_star_identity import page
from .check_full_opponent import sections,supported
from .anonymous_projection import match
from .radar_world import meters


def positions(points):
    return np.array([meters(max(13,min(x,210)),max(10,min(y,118))) for x,y,*_ in points]).reshape(-1,2)


def peer_frames():
    peers={}
    for start,_,rows,result in sections():
        if not supported(result):continue
        for i,row in enumerate(rows):
            groups=[positions([(int(p[0]),int(p[1])+3) for p in row if p[c]>=160]) for c in (3,2)]
            if all(5<=len(g)<=11 for g in groups):peers[start+i]=groups
    return peers


def score(points,peers,live,cuts):
    stats=Counter()
    for i,groups in peers.items():
        if i not in live or i-9 not in peers or i+9 not in peers or any(t in cuts for t in range(i-8,i+10)):continue
        stats['frames']+=1
        for side in range(2):
            pts=points[i][side]
            stats['predictions']+=len(pts)
            stats['peer_markers']+=len(groups[side])
            for label,offset,flip in (('aligned',0,0),('earlier',-9,0),('later',9,0),('other',0,1)):
                stats[label]+=len(match(pts,peers[i+offset][side^flip],1.6)[0])
    return stats


def camera(folder,peers,shared_cuts=()):
    file=next(folder.glob('auto_166*/match_analysis.json'))
    v=json.loads(file.read_text())
    assert v['source']==dict(url='https://www.twitch.tv/videos/2953157619',offset_s=1480,match_id=1664581) and v['fps']==6
    f=v['frames']
    assert len(f)==6085
    live={i for i,t in enumerate(f) if t['vis']}
    cuts={i for i,t in enumerate(f) if t['cut']}
    cuts.update(shared_cuts)
    camera=[[np.array([p[1:3] for p in t[k]]).reshape(-1,2) for k in 'ha'] for t in f]
    s=page(file.with_name('lineup.html'))['solo']
    assert s['match_id']==1664581 and s['start']==1480 and len(s['frames'])==len(f)
    radar=[[positions(p for p in group if p[3]>=190) for group in t] for t in s['frames']]
    result=dict(source=v['coverage'].get('anonymous_pitch',{}).get('source','camera'),
                world=score(camera,peers,live,cuts),radar=score(radar,peers,live,cuts),
                observed=sum(len(g) for i in live for g in camera[i]),
                coverage=v['coverage']['reconstruction'],continuity=v['coverage'].get('track_continuity'))
    print(folder.name,result['world'],result['radar'],result['observed'],flush=True)
    return result,live,cuts


def check(folder):
    peers=peer_frames()
    old,live,cuts=camera(LAB/'star-integrated',peers)
    new,new_live,new_cuts=camera(folder,peers)
    assert live==new_live
    if cuts!=new_cuts:
        union=cuts|new_cuts
        old,_,_=camera(LAB/'star-integrated',peers,union)
        new,_,_=camera(folder,peers,union)
    assert old['world']['frames']==new['world']['frames']
    if new['source']=='paired_hud':
        w=new['world']
        assert w['predictions']>=5000 and w['aligned']>=.7*w['predictions']
        assert w['aligned']>=5*max(w['earlier'],w['later'],w['other'])
    assert new['continuity'] and new['continuity']['live_samples']==len(live)
    save(folder/'cross-check.json',dict(previous=old,current=new))

if __name__=='__main__':
    import sys
    check(LAB/sys.argv[1])
