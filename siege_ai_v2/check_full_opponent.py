"""Measure cross-feed support over the clock-aligned part of each half."""
from pathlib import Path
import numpy as np
from .baseline import LAB,save
from .check_star_identity import page
from .view_pair import paired_time
from .adapt_temporal import guard,crops,resolve_twitch_hls_url
from .pair_shapes import infer,agreement,supported


def source():
    pair=page(next((LAB/'solo-integrated').glob('auto_1664581*/pair-review.html')))
    assert pair['mid']==1664581 and [v['vod'] for v in pair['views']]==['2953157619','2953135352']
    assert all(w['shift']==[0,3] for w in pair['windows'])
    return pair


def capture():
    import torch,cv2,time
    from .temporal_radar import TemporalRadar
    guard()
    pair=source()
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    start=time.perf_counter()
    model=TemporalRadar().to('cuda',memory_format=torch.channels_last).eval()
    model.load_state_dict(torch.load(Path(__file__).with_name('models')/'pair-discs-v1.pt',
                                      weights_only=True,map_location='cpu'))
    url,_=resolve_twitch_hls_url(pair['views'][1]['vod'],prefer_height=720)
    for k,period in enumerate(pair['periods']):
        seconds=int(period['end']-period['start'])
        t=round(period['start']+period['delta'],3)
        rows=[]
        batch=[]
        for img in crops(url,t,seconds,hz=6,preroll=True):
            if not batch:batch.append(img)
            batch.append(img)
            if len(batch)==98:
                rows.extend(infer(model,batch,guard)[1:-1])
                del batch[:-2]
        if len(batch)>1:rows.extend(infer(model,batch+[batch[-1]],guard)[1:-1])
        assert len(rows)==seconds*6
        np.savez_compressed(LAB/f'opponent-marks-{k}.npz',points=np.concatenate(rows),
            offsets=np.cumsum([0]+[len(r) for r in rows]),time=t,source=pair['views'][1]['vod'])
        print(k,len(rows),round(time.perf_counter()-start,1),flush=True)


def sections():
    pair=source()
    p=np.load(LAB/'solo-stream.npz')
    assert p['vod']==pair['views'][0]['vod'] and p['hz']==6
    primary=np.split(p['points'],p['offsets'][1:-1])
    for k,period in enumerate(pair['periods']):
        a=np.load(LAB/f'opponent-marks-{k}.npz')
        assert a['source']==pair['views'][1]['vod'] and abs(a['time']-paired_time(pair['periods'],period['start']))<.001
        other=np.split(a['points'],a['offsets'][1:-1])
        i=round((period['start']-int(p['start']))*6)
        for j in range(0,len(other),96):
            m=min(j+96,len(other))
            if m-j<36:continue
            if any(paired_time(pair['periods'],period['start']+t/6) is None for t in range(j,m)):continue
            x,y=primary[i+j:i+m],other[j:m]
            result=agreement(x,y,[0,3])
            yield i+j,x,y,result


def check(worker=False):
    from math import dist
    path=next((LAB/'star-integrated').glob('auto_1664581*/lineup.html')) if worker else LAB/'star-review.html'
    data=page(path)['solo']
    hits={p['i']:p['key'] for p in data['selected']['sightings']}
    stats=[]
    seen=[]
    for start,x,y,result in sections():
        ok=supported(result)
        stats.append(dict(start=start,ok=ok,frames=len(x),controls=result['controls']))
        for j,groups in enumerate(result['rows']):
            i=start+j
            if i not in hits:continue
            pt=next(p[:2] for p in data['frames'][i][0] if p[2]==hits[i])
            paired=any(p[:2]==pt for p in groups[0])
            peers=[len(groups[0])-int(paired),len(groups[1])]
            status=('window rejected' if not ok else 'too few shared peers' if min(peers)<3
                    else 'corroborated' if paired else 'unresolved')
            seen.append(dict(i=i,ok=ok,paired=paired,peers=peers,status=status,
                          nearest=round(min((dist(pt,[int(r[0]),int(r[1])+3]) for r in y[j] if r[3]>=160),default=999),2)))
    summary=dict(sections=len(stats),supported=sum(s['ok'] for s in stats),tested=len(seen),
                 matched=sum(s['paired'] and s['ok'] for s in seen))
    from collections import Counter
    summary['breakdown']=dict(Counter(s['status'] for s in seen))
    summary['outside_checked_windows']=len(hits)-len(seen)
    if not worker:assert next(s for s in seen if s['i']==4066)['status']=='too few shared peers'
    print(summary)
    save(LAB/('opponent-worker.json' if worker else 'opponent-comparison.json'),dict(summary=summary,windows=stats,stars=seen))


if __name__=='__main__':
    import sys
    if '--capture' in sys.argv:capture()
    check('--worker' in sys.argv)
