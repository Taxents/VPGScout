"""One source stream. Compare automatic playback with shifted controls and the existing desktop cache."""
from collections import Counter
from copy import deepcopy
import json
import numpy as np
from .baseline import APP,LAB,save
from .check_star_identity import page
from .check_paired_radar import fixture
from .check_trajectory import measure,build
from .radar_observations import read
from .desktop_motion import paired_playback,export
from .lineup_report import write_view
from .marker_witness import refine


def run():
    data,d=fixture()
    src=APP/'dist/runs/auto_1658021_atlantico_cf_vs_siege_at_4970/match_analysis.json'
    tr=data['tracking']
    z=np.load(LAB/'witness.npz')
    assert z['track_key']==data['track_key'] and z['vod']==data['vod']
    rows=np.split(z['points'],z['offsets'][1:-1])
    raw=read(LAB/'paired-radar.npz',data,d)
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    ledger=json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    data['motion']=build(data,d)
    baseline=paired_playback(data,d['live'],raw,d)
    results={}
    for lag in (None,-9,9,0):
        m=deepcopy(baseline)
        if lag is not None:refine(tr,m,raw,rows[lag:]+rows[:lag],d['live'],blocked)
        metrics=measure(data,d,m)
        cache=export(src,data,m)
        report=dict(total=sum(map(Counter,metrics.values()),Counter()),rcb=metrics['RCB'],
                    native=len(cache['spans']),links=m.get('witness_links',0),
                    windows=m.get('second_reader_windows',0))
        print(lag,report,flush=True)
        results[str(lag)]=report
    data['motion']=m
    assert ledger==json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    write_view(data,LAB/'witness-automatic.html')
    saved=page(LAB/'ball-motion.html')
    m=saved['motion']
    for key in ('fills','replacements','ball_conflicts','marker_conflicts'):
        m[key]={int(k):v for k,v in m.get(key,{}).items()}
    assert tr==saved['tracking']
    orig=export(src,saved,m)
    current=json.loads((APP/'dist/playback-cache'/(src.parent.name+'.json')).read_bytes())
    before=measure(saved,d,m)
    refine(tr,m,raw,rows,d['live'],blocked)
    after=measure(saved,d,m)
    alt=export(src,saved,m)
    new=[s for s in alt['spans'] if s not in orig['spans']]
    assert all(s in alt['spans'] for s in orig['spans'])
    expected=json.loads(json.dumps(orig))
    assert all(current[k]==v for k,v in expected.items() if k!='spans')
    assert current['spans'] in (orig['spans'],orig['spans']+new)
    dest=LAB/'witness/playback-cache'
    dest.mkdir(exist_ok=True,parents=True)
    current['spans']=orig['spans']+new
    (dest/(src.parent.name+'.json')).write_text(json.dumps(current,separators=(',',':')),encoding='utf8')
    results['saved']=dict(before=before,after=after,added=new)
    print('Saved',before['RCB'],after['RCB'],len(new),sum(len(w['points'])-2 for w in new))
    write_view(saved,LAB/'witness-saved.html')
    save(LAB/'witness-audit.json',results)


if __name__=='__main__':run()
