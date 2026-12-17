"""Replay three held openings through automatic layout selection and the lineup report."""
import json,time,cv2,torch
from .baseline import LAB,save,digest
from .ball_data import read
from .classic_radar import WEIGHTS
from .triangle_radar import MODEL
from .check_openings import CASES,VOD
from .coverage import inspect_broadcast
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .lineup_report import write_report


def check():
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    results=[]
    for mid,base,clubs,tags in CASES:
        guard()
        info=read(f'handles-{mid}.json')
        if (info['match_id'],info['clubs'],info['vod'],info['offset'])!=(mid,clubs,VOD,base):
            raise ValueError('Different lobby source')
        t=time.perf_counter()
        stream=stream_hls_slice_to_memory(url,base,38,target_fps=6,extract_audio=False,track_symbols=True)
        try:
            frames=stream['frames']
            symbols=stream['symbols']
            if symbols['error']:raise RuntimeError(symbols['error'])
            ing,cov=inspect_broadcast(frames,6,VOD,*clubs,tags)
            if list(cov['scoreboard'])!=list(tags):raise ValueError('Fixture tag mismatch')
            live=ing.live_frame_mask
            layout=symbols.get('layout','circles')
            folder=LAB/f'layout-{mid}'
            folder.mkdir(exist_ok=True)
            result=write_report(folder,mid,clubs,info['players'],info['lobby'],symbols,
                6,base,'https://www.twitch.tv/videos/'+VOD,live,cuts=ing.cut_frames)
            data=json.JSONDecoder().raw_decode((folder/'lineup.html').read_text(encoding='utf8').split('const data=',1)[1])[0]
            tr=data['tracking']
            result.update(mid=mid,layout=layout,vod=VOD,offset=base,model=data['model'],
                seconds=round(time.perf_counter()-t,3),frames=len(live),live=sum(map(int,live)),
                opening=tr and tr['opening_s'],scope='Opening excerpt, fixture not independently verified')
            print(result,flush=True)
            results.append(result)
            save(folder/'detections.json',dict(mid=mid,vod=VOD,offset=base,model=data['model'],
                live=[bool(x) for x in live],cuts=list(map(int,ing.cut_frames)),symbols=symbols))
        finally:
            stream['frames'].close()
    save(LAB/'layout-checks.json',results)
    if any(not r['opening'] or r['model']!=digest(MODEL if r['mid']==1665009 else WEIGHTS)
           for r in results):raise ValueError('Unexpected layout or opening')


def stored():
    for mid,base,clubs,tags in CASES:
        folder=LAB/f'layout-{mid}'
        d=json.loads((folder/'detections.json').read_text())
        info=read(f'handles-{mid}.json')
        w=MODEL if d['symbols'].get('layout')=='triangles' else WEIGHTS
        if not (d['mid']==info['match_id']==mid and info['clubs']==clubs and
                d['offset']==info['offset']==base and d['vod']==info['vod']==VOD and d['model']==digest(w)):
            raise ValueError('Different source or model')
        print(mid,write_report(folder,mid,clubs,info['players'],info['lobby'],d['symbols'],
            6,base,'https://www.twitch.tv/videos/'+VOD,d['live'],cuts=d['cuts']))


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--stored',action='store_true')
    if parser.parse_args().stored:stored()
    else:check()

