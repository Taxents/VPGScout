"""Audit partial replay recovery on saved and fresh 1658021 measurements."""
import json
from .check_interleaved import inputs,LAB,APP,paired_playback,export,build,save,write_view
from .check_flight_radar import load,rows,page


def run(edge=False):
    from unittest.mock import patch
    from contextlib import nullcontext
    def playback(*args,**kwargs):
        with nullcontext() if edge else patch('siege_ai_v2.radar_edge.recover',return_value=[]):
            return paired_playback(*args,**kwargs)
    baseline,tag=('partial','edge') if edge else ('centre','partial')
    data,d,raw,tmp=inputs()
    name='auto_1658021_atlantico_cf_vs_siege_at_4970'
    source=APP/'dist/runs'/name/'match_analysis.json'
    data['motion']=build(data,d)
    layer=playback(data,d['live'],raw,d,interleaved=tmp)
    current=json.loads((LAB/(baseline+'-saved-cache.json')).read_text())
    trial=json.loads(json.dumps(export(source,data,layer)))
    assert all(current[k]==trial[k] for k in ('run','source_crc','side','count','cuts'))
    assert all(p in trial['joint'] for p in current['joint'])
    additions=[p for p in trial['joint'] if p not in current['joint']]
    print('Desktop',[(p['start'],len(p['points']),p['first'],p['last']) for p in additions],flush=True)
    saved=layer
    data,d=load('icon')
    data['motion']=build(data,d)
    layer=playback(data,d['live'],rows('paired-radar'),d,interleaved=rows('interleaved'))
    old=page(LAB/(baseline+'-review.html'))['motion']
    layer['hud_losses']=old['hud_losses']
    added=[s for s in layer['spans'] if (s['method']=='paired radar edge' if edge else 'paired_checks' in s)]
    print('Worker',[(s['key'],s['first_fill'],s['last_fill']) for s in added])
    assert layer['analysis_eligible'] is False
    for i,fr in old['fills'].items():
        assert all(p in layer['fills'][int(i)]['team'] for p in fr['team'])
    assert layer['counts']['team']==old['counts']['team']+sum(w['last_fill']-w['first_fill']+1 for w in added)
    if edge:
        # Only migrate a path when both reports produce the same role and coordinates.
        def signature(layer,s):
            k=s['key'][0]
            return (k,s['left'],s['right'],s['ticks'],
                    [next(p[1:3] for p in layer['fills'][i]['team'] if p[0]==k)
                     for i in range(s['first_fill'],s['last_fill']+1)])
        shared=[s for s in saved['spans'] if s['method']=='paired radar edge' and
                any(signature(saved,s)==signature(layer,w) for w in added)]
        additions=[p for p in additions if any(s['left']<=p['start'] and p['agreement']==[i for i in s['ticks'] if i>=p['start']]
                   and len(p['points'])==s['right']-p['start']+1 for s in shared)]
        print('Shared',[(p['start'],len(p['points'])) for p in additions])
        assert len(additions)==len(shared)==2
    current['joint'].extend(additions)
    save(LAB/(tag+'-saved-cache.json'),current)
    write_view(data,LAB/(tag+'-review.html'))

if __name__=='__main__':
    import sys
    run('--edge' in sys.argv)
