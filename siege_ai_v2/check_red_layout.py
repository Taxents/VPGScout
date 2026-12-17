"""Cross-fixture GPU and offline regression for the red-opponent broadcast."""
import json,time,sys
import numpy as np
from collections import Counter
from .check_transfer_discs import ROOT,MID,START,CLUBS,VOD,TAGS,guard,read,save,write_report,write_view,page,load
from .check_transfer_centres import score,replay,opposition
from .replay_motion import build
from .desktop_motion import paired_playback
from .red_layout import apply
from .radar_resets import relocations
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .coverage import inspect_broadcast
from .baseline import LAB

OUT=ROOT/'combined'


def setup():
    data=page(ROOT/'lineup.html')
    d=json.loads((ROOT/'detail.json').read_text())
    raw,temp=[load(ROOT/(k+'.npz'),data,d) for k in ('paired','interleaved')]
    z=np.load(ROOT/'red.npz')
    r=np.split(z['points'],z['offsets'][1:-1])
    classic=json.loads((ROOT/'classic.json').read_text())
    sym=dict(rows=classic['rows'],red_shapes=r,red_votes=classic['votes'],paired=raw,interleaved=temp)
    assert apply(sym)
    return sym,d


def assess(data):
    tr,m=data['tracking'],data['motion']
    live_set=set(m['live_samples'])
    total=Counter()
    frames=[]
    for i,f in enumerate(tr['frames']):
        fills=m['fills'].get(str(i),{})
        own=f['team']+fills.get('team',[])
        other=f['other']+fills.get('other',[])
        frames.append(other)
        if i not in live_set:continue
        total.update(own=len(own),other=len(other),both=int(min(len(own),len(other))>=8),
                     complete=int(len(own)==len(other)==11),overflow=int(max(len(own),len(other))>11))
    return dict(total=total,open_s=tr['opening_s'],bound=sum(bool(s.get('symbol')) for s in tr['slots']),
        raw=score(replay(data,'raw'))['total'],motion=score(replay(data,'motion'))['total'],
        opponents=opposition(frames),gaps=len(m['unresolved']),excluded=tr['excluded'])


def review(sym,d,folder):
    info=read(f'handles-{MID}.json')
    live_set={i for i,v in enumerate(d['live']) if v}
    folder.mkdir(exist_ok=True,parents=True)
    capture={}
    write_report(folder,MID,CLUBS,info['players'],info['lobby'],sym,6,START,
        'https://www.twitch.tv/videos/'+VOD,d['live'],cuts=d['cuts'],capture=capture)
    data=capture['data']
    data['motion']=build(data,d)
    paired_playback(data,d['live'],sym['paired'],interleaved=sym['interleaved'])
    write_view(data,folder/'motion.html')
    current=page(folder/'motion.html')
    old=page(ROOT/'motion.html')
    assert current['motion']['analysis_eligible'] is False
    assert old['tracking']['side']==current['tracking']['side']
    extra={i for a,b in d.get('fades',[]) for i in range(a,b)}
    assert set(old['motion']['live_samples'])|extra==set(current['motion']['live_samples'])==live_set
    out=dict(before=assess(old),after=assess(current),votes=sym['red_votes'],live=len(live_set),
             scope='Generic VPG tag. Opponent identity unverified. Anonymous detector test only.')
    print(out,flush=True)
    save(folder/'audit.json',out)


def fresh(fades=False,probe=False):
    import cv2,torch
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    guard()
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    folder=ROOT/('decimal' if probe else 'fades' if fades else 'fresh')
    for start,length in ([(START,900)] if fades else [(4970,120),(START,900)]):
        before=time.perf_counter()
        def progress(stage,pct,msg):
            guard()
            if pct!=getattr(progress,'last',None):print(stage,pct,msg,flush=True)
            progress.last=pct
        stream=stream_hls_slice_to_memory(url,start,length,target_fps=6,extract_audio=False,
            progress_cb=progress,track_symbols=True,radar_pairs=True,interleaved=True)
        try:
            sym=stream['symbols']
            print(start,len(sym['rows']),sym.get('red_votes'),list(sym),flush=True)
            if start!=START:
                assert 'red_shapes' not in sym and sym.get('paired') and len(sym['rows'])==720
                continue
            assert sym['red_applied']
            board_log=[]
            ing,cov=inspect_broadcast(stream['frames'],6,VOD,*CLUBS,TAGS,progress,
                radar_pairs=sym["paired"] if fades else None,board_log=board_log)
            if probe:
                folder.mkdir(exist_ok=True)
                save(folder/'board.json',dict(samples=board_log,changes=cov['score_changes'],score=cov['last_score']))
                print(cov['last_score'],cov['score_changes'],flush=True)
                assert [s['score'] for s in cov['score_changes']]==['1-0','2-0','3-0','4-0','5-0','5-1','6-1','7-1']
            live=list(map(bool,ing.live_frame_mask))
            cuts=set(map(int,ing.cut_frames))
            resets=relocations(sym,live,cuts,6)
            for r in resets:cuts.update([r['first'],r['return_frame']])
            detail=dict(match_id=MID,offset=START,fps=6,live=live,cuts=sorted(cuts),
                scoreboard=cov['scoreboard'],last_score=cov.get('last_score'),resets=resets,fades=cov.get("scoreboard_fades",[]))
            review(sym,detail,folder)
            detail.update(wall_s=time.perf_counter()-before,reserved_mib=torch.cuda.max_memory_reserved()//2**20)
            save(folder/'detail.json',detail)
        finally:stream['frames'].close()


def anonymous_review():
    data=page(ROOT/'decimal'/'motion.html')
    tr=data['tracking']
    tr['slots']=[dict(role=s['role'],symbol=s.get('symbol'),tags=[],point=s.get('point'))
                 for s in tr['slots']]
    tr.update(triangles=[],weak_reveals=[],movement=[])
    data.update(players=[],lobby=None,clubs=['VPG (unverified)','SG (unverified)'],
                match_id='unverified',review_players=[],
                summary=dict(lobby_slots=0,radar_slots=sum(bool(s['symbol']) for s in tr['slots'])))
    assert not data['motion']['analysis_eligible']
    assert all(k not in json.dumps(data) for k in ('"uid"', '"vpg_user_id"', '"suggestion"'))
    write_view(data,LAB/'red-review.html')


if __name__=='__main__':
    if '--probe' in sys.argv:
        fresh(True,True)
        anonymous_review()
    elif '--fades' in sys.argv:fresh(True)
    elif '--fresh' in sys.argv:fresh()
    else:review(*setup(),OUT)

