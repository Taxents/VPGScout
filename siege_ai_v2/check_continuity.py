"""Measure the detector, track filters and HTML playback independently on the installed fixture."""
from collections import Counter
import json
from .baseline import APP,LAB,save,digest
from .classic_radar import WEIGHTS
from .lineup_tracking import usable
from .radar_recovery import recover
from .replay_motion import build


def gaps(times,live,cuts,fps):
    lengths=[]
    prior=None
    for i,ok in enumerate(live):
        if not ok or i in cuts:prior=None
        if ok and i in times:
            if prior is not None and i>prior+1:lengths.append(i-prior-1)
            prior=i
    return dict(visible=len(times),interruptions=len(lengths),
                short=sum(v<=fps*.5 for v in lengths),long=sum(v>fps for v in lengths))


def run():
    folder=APP/'dist'/'runs'/'auto_1658021_atlantico_cf_vs_siege_at_4970'
    data=json.JSONDecoder().raw_decode((folder/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
    detail=json.loads((folder/'camera-control.json').read_text())
    source=json.loads((LAB/'radar-recovery.json').read_text())
    tr=data['tracking']
    frames=tr['frames']
    rows=source['rows']
    assert (source['start'],source['fps'],source['vod'],source['match_id'],source['weights'],len(rows))==(
        tr['start'],tr['fps'],data['vod'],data['match_id'],digest(WEIGHTS),len(frames))
    checked=0
    for i,f in enumerate(frames):
        for k,x,y,seg,q in f['team']:
            assert any(s==k and x==u and y==v for u,v,s,_ in rows[i])
            checked+=1
    live=detail['live']
    current=build(data,detail)
    bounds=set(current['boundaries'])
    disputed={(i,p['symbol']) for p in data.get('disputed_tracks',[]) for i in range(p['first'],p['last']+1)}
    trials=recover(tr,rows,live,bounds,disputed)
    def summary(times):return gaps(times,live,bounds,tr['fps'])
    def fill(m,k):
        return {int(i) for i,f in m['fills'].items() if any(p[0]==k for p in f['team'])}
    result={}
    for slot in tr['slots']:
        k=slot['symbol']
        obs={i:p for i,f in enumerate(frames) for p in f['team'] if p[0]==k}
        reasons=Counter()
        for i,ok in enumerate(live):
            if not ok or i in obs:continue
            options=[q for _,_,s,q in usable(rows[i]) if s==k]
            reasons['no_peak' if not options else 'weak_only' if max(options)<.58 else 'rejected']+=1
        smooth=obs.keys()|fill(current,k)
        new={i for w in trials if w['symbol']==k for i,xy in w['samples']}
        result[slot['role']]=dict(symbol=k,segments=len({p[3] for p in obs.values()}),missing=dict(reasons),
            observed=summary(obs),installed_motion=summary(obs.keys()|fill(data['motion'],k)),
            revised_motion=summary(smooth),experimental_upper_bound=summary(smooth|new))
    report=dict(match=data['match_id'],track_key=data['track_key'],live=sum(live),reproduced=checked,
                both_empty=sum(ok and not f['team'] and not f['other'] for ok,f in zip(live,frames,strict=True)),
                opponent_fragments=len({p[2] for f in frames for p in f['other']}),roles=result)
    save(LAB/'continuity-audit.json',report)
    for k,v in result.items():
        print(k,v['missing'],*[v[key]['short'] for key in ('observed','installed_motion','revised_motion','experimental_upper_bound')])
    for key in ('observed','installed_motion','revised_motion','experimental_upper_bound'):
        print(key,dict(sum((Counter(v[key]) for v in result.values()),Counter())))


if __name__=='__main__':run()
