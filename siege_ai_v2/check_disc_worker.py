"""Confirm that disc paths only affect the display and use the exact worker timeline."""
import json,shutil
from .baseline import LAB,digest,save
from .check_star_identity import page
from .replay_motion import distance
from .radar_world import meters


def run(tag='disc'):
    folder=next((LAB/(tag+'-worker')).glob('auto_1658021*'))
    previous=LAB/'excursion-worker'/folder.name
    for name in ['camera-control.json','lineup-control.json','lineup-players.json','match_analysis.json']:
        print(name,digest(previous/name)==digest(folder/name))
    data=page(folder/'lineup.html')
    old=page(previous/'lineup.html')
    assert all(data[k]==old[k] for k in ('control','tracking','track_key'))
    m=data['motion']
    assert m['analysis_eligible'] is False
    oldm=old['motion']
    assert oldm['live_samples']==m['live_samples'] and m['boundaries']==oldm['boundaries']
    spans=[s for s in m['spans'] if s['method'] in ('disc motion','sensor handoff')]
    assert len(spans)==m['disc_windows']+m.get('handoff_windows',0)
    flipped=set(json.loads((folder/'match_analysis.json').read_text())['rotated_frames'])
    cache=json.loads((folder/'playback.json').read_text())
    windows=[]
    for s in spans:
        a,b=s['left'],s['right']
        k=s['key'][0]
        assert any(p['symbol']==k and p['left']==a and p['right']==b for p in oldm['unresolved'])
        pts=[]
        for i in range(a+1,b):
            dots=data['tracking']['frames'][i]['team']+m['fills'][str(i)]['team']
            p,=[p for p in dots if p[0]==k]
            assert p[4]==0 and len(dots)<=11
            assert not any(q[0]!=k and distance(p[1:3],q[1:3])<1.6 for q in dots)
            pts.append(meters(p[1],p[2],i in flipped))
        import math
        found=[c['id'] for c in cache['spans'] if c['start']<=a and c['start']+len(c['points'])>b and
               all(math.dist(c['points'][i-c['start']],p)<.002 for i,p in enumerate(pts,a+1))]
        windows.append([k,a,b,len(s['ticks']),len(s.get('camera_match',[])),found])
    print(windows)
    out=dict(windows=windows,added=sum(b-a-1 for k,a,b,*_ in windows),
        before=len(oldm['unresolved']),after=len(m['unresolved']))
    assert out['before']-out['after']==len(windows)
    save(LAB/(tag+'-worker-audit.json'),out)
    shutil.copyfile(folder/'lineup.html',LAB/(tag+'-review.html'))


if __name__=='__main__':
    import sys
    run('handoff' if '--handoff' in sys.argv else 'disc')
