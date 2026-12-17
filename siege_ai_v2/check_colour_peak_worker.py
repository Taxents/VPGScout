"""Compare a fresh run against the saved replay without writing to dist."""
import json, math, shutil, sys, zlib
from .baseline import APP, LAB
from .check_star_identity import page
from .radar_world import meters

def check(tag):
    name='auto_1658021_atlantico_cf_vs_siege_at_4970'
    folder=LAB/tag/name
    data=page(folder/'lineup.html')
    m=data['motion']
    assert not m['analysis_eligible'] and data['match_id']==1658021
    control=LAB/'icon-worker'/name
    for f in ('lineup-players','lineup-control','lineup-ball','camera-control','marker-links'):
        assert (folder/(f+'.json')).read_bytes()==(control/(f+'.json')).read_bytes(),f
    prior=json.loads((LAB/'edge-saved-cache.json').read_bytes())
    z=json.loads((LAB/'colour-peak-candidate.json').read_bytes())
    assert prior['run']==z['run']==name and prior['source_crc']==z['source_crc']==zlib.crc32(
        (APP/'dist/runs'/name/'match_analysis.json').read_bytes())
    assert prior['side']==z['side']
    spans=[s for s in m['spans'] if s['method']=='colour peaks']
    print([(s['key'],s['left'],s['right'],len(s['colour_checks'])) for s in spans])
    [s]=[s for s in spans if s['key'][0]==6 and s['left']==709 and s['right']==732]
    [rcb]=[p for p in z['spans'] if p['start']==709 and p['id']==215 and p.get('end_id')==222]
    assert len(rcb['points'])==24 and not rcb['replaced'] and rcb not in prior['spans']
    for i,point in enumerate(rcb['points'],709):
        row=data['tracking']['frames'][i] if i in (709,732) else m['fills'][str(i)]
        [p]=[p for p in row['team'] if p[0]==6]
        assert math.dist(meters(*p[1:3]),point)<.01,(i,p,point)
    prior['spans'].append(rcb)
    (LAB/'peak-saved-cache.json').write_text(json.dumps(prior,separators=(',',':')),encoding='utf8')
    shutil.copyfile(folder/'lineup.html',LAB/'peak-review.html')

if __name__=='__main__':check(sys.argv[1])
