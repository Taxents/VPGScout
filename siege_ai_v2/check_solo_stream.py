"""Exercise the actual queue video/audio graph and anonymous single-source report."""
import json,time,torch,numpy as np,cv2
from .baseline import LAB,save
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .solo_radar import build


def run():
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    folder=next((LAB/'opposing-integrated').glob('auto_1664581*'))
    d=json.loads((folder/'camera-control.json').read_bytes())
    vod='2953157619'
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    start=time.perf_counter()
    def report(stage,pct,msg):
        guard()
        if '00/' in msg:print(msg,flush=True)
    pack=stream_hls_slice_to_memory(url,1480,1014,6,extract_audio=False,progress_cb=report,
                                    track_symbols=True,radar_pairs=True)
    try:
        n=len(pack['frames'])
        rows=pack['symbols']['anonymous_shapes']
        assert len(rows)==n and abs(n-6084)<=1 and n<=len(d['live'])
        np.savez_compressed(LAB/'solo-stream.npz',points=np.concatenate(rows),
            offsets=np.cumsum([0]+[len(r) for r in rows]),vod=vod,start=1480,hz=6)
        out=build(rows,d['live'][:n],d['cuts'])
        assert out and not out['analysis_eligible']
        stats=dict(seconds=time.perf_counter()-start,count=n,**{k:v for k,v in out.items() if k!='frames'})
        save(LAB/'solo-stream.json',stats)
        print(stats)
    finally:pack['frames'].close()


if __name__=='__main__':run()
