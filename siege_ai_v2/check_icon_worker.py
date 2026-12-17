"""Audit actual worker output, then verify the native export against the same source."""
import json
from .check_flight_radar import LAB, load
from .desktop_motion import export
from .lineup_report import write_view


def check():
    data,d = load('icon')
    old,previous = load('collection')
    assert d==previous
    old['camera']['cues']['elapsed_s']=data['camera']['cues']['elapsed_s']
    assert {k:v for k,v in data.items() if k!='motion'}=={k:v for k,v in old.items() if k!='motion'}
    m=data['motion']
    spans=[s for s in m['spans'] if s['method']=='ball icon occlusion']
    assert {(s['key'][0],s['left'],s['right']) for s in spans}=={(6,4787,4798),(9,5293,5299)}
    assert m['icon_windows']==2 and m['analysis_eligible'] is False
    for s in spans:
        for i in range(s['left']+1,s['right']):
            assert not any(p[0]==s['key'][0] for p in data['tracking']['frames'][i]['team'])
            hits=[p for p in m['fills'][str(i)]['team'] if p[0]==s['key'][0]]
            assert len(hits)==1 and hits[0][4]==0
    old_root,root=[next((LAB/(tag+'-worker')).glob('auto_1658021*')) for tag in ('collection','icon')]
    assert (root/'match-evidence.json').read_bytes()==(old_root/'match-evidence.json').read_bytes()
    write_view(data,LAB/'icon-review.html')
    for key in ('fills','replacements','ball_conflicts'):
        m[key]={int(i):p for i,p in m[key].items()}
    cache=export(root/'match_analysis.json',data,m)
    print([p for p in cache['joint'] if p['start'] in (4787,5293)])
    assert any(p['start']==4787 and p.get('camera_pair') for p in cache['joint'])


if __name__=='__main__':check()

