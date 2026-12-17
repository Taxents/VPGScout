"""Cross-fixture comparison using anonymous HUD positions. No match or scouting writes."""
from collections import Counter
import json,time
from .baseline import LAB,save
from .ball_data import read
from .check_openings import CASES,VOD
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .coverage import inspect_broadcast
from .lineup_report import write_report,write_view
from .radar_resets import relocations
from .radar_observations import save as archive,read as load
from .replay_motion import build
from .desktop_motion import paired_playback
from .check_star_identity import page

ROOT=LAB/'transfer-discs'
MID,START,CLUBS,TAGS=CASES[1]


def capture():
    import cv2,torch
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    guard()
    info=read(f'handles-{MID}.json')
    assert (info['match_id'],info['clubs'],info['vod'],info['offset'])==(MID,CLUBS,VOD,START)
    ROOT.mkdir(exist_ok=True)
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    begin=time.perf_counter()
    def progress(stage,pct,msg):
        if pct!=getattr(progress,'last',None):print(stage,pct,msg,flush=True)
        progress.last=pct
        guard()
    stream=stream_hls_slice_to_memory(url,START,900,target_fps=6,extract_audio=False,
            progress_cb=progress,track_symbols=True,radar_pairs=True,interleaved=True)
    try:
        symbols=stream['symbols']
        print('streams',list(symbols),symbols.get('layout'),symbols.get('red_votes'),flush=True)
        if 'red_shapes' in symbols:
            import numpy as np
            shapes=symbols['red_shapes']
            np.savez_compressed(ROOT/'red.npz',points=np.concatenate(shapes),offsets=np.cumsum([0]+list(map(len,shapes))))
        save(ROOT/'classic.json',dict(rows=symbols['rows'],votes=symbols.get('red_votes')))
        if '--shapes' in __import__('sys').argv:return
        ing,cov=inspect_broadcast(stream['frames'],6,VOD,*CLUBS,TAGS,progress)
        print(cov['scoreboard'],cov.get('last_score'),cov.get('clock_bins'),flush=True)
        live=list(map(bool,ing.live_frame_mask))
        cuts=set(map(int,ing.cut_frames))
        resets=relocations(symbols,live,cuts,6)
        for r in resets:cuts.update([r['first'],r['return_frame']])
        detail=dict(match_id=MID,offset=START,fps=6,live=live,cuts=sorted(cuts),
            scoreboard=cov['scoreboard'],last_score=cov.get('last_score'),clock_bins=cov.get('clock_bins'),
            resets=resets,scope='Technical validation only. Generic VPG tag. No verified opponent.')
        cap={}
        write_report(ROOT,MID,CLUBS,info['players'],info['lobby'],symbols,6,START,
            'https://www.twitch.tv/videos/'+VOD,live,cuts=cuts,capture=cap)
        data=cap['data']
        assert data['tracking'] and data['tracking']['opening_mode']!='triangles'
        for key in ('paired','interleaved'):
            archive(ROOT/(key+'.npz'),symbols[key],mid=MID,vod=VOD,start=START,fps=6,live=live,
                cuts=cuts,model=data['model'],track_key=data['track_key'])
        detail['wall_s']=time.perf_counter()-begin
        detail['reserved_mib']=torch.cuda.max_memory_reserved()//2**20
        save(ROOT/'detail.json',detail)
    finally:stream['frames'].close()


def run():
    data=page(ROOT/'lineup.html')
    d=json.loads((ROOT/'detail.json').read_text())
    raw,temp=[load(ROOT/(k+'.npz'),data,d) for k in ('paired','interleaved')]
    data['motion']=build(data,d)
    m=paired_playback(data,d['live'],raw,interleaved=temp)
    print({k:m.get(k) for k in ('disc_windows','paired_windows','second_reader_windows','witness_error')})
    print('gaps',Counter(g['reason'] for g in m['unresolved']))
    print('roles',[(p['role'],p.get('symbol')) for p in data['tracking']['slots']])
    print('counts',Counter(p['method'] for p in m['spans']))
    print('recoveries',Counter(p['key'][0] for p in m['spans'] if p['method']=='disc motion'))
    write_view(data,ROOT/'motion.html')


if __name__=='__main__':
    import sys
    if '--capture' in sys.argv:capture()
    run()
