"""Exercise the actual HLS reader on three public matches. Keep sparse observations."""
from .baseline import LAB,save
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
import torch,cv2,numpy as np,time


def run():
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    stats=[]
    for vod,start,seconds,expected in [('2954983539',3043,1060,'discs'),('2952239231',4967,165,'triangles'),('2953157619',1480,165,'triangles')]:
        url,_=resolve_twitch_hls_url(vod,prefer_height=720)
        t=time.perf_counter()
        pack=stream_hls_slice_to_memory(url,start,seconds,6,extract_audio=False,
            progress_cb=lambda *_:guard(),track_symbols=True,radar_pairs=True)
        try:
            sym=pack['symbols']
            n=len(pack['frames'])
            row=dict(vod=vod,start=start,n=n,layout=sym.get('shape_layout'),votes=sym.get('layout_votes'),
                     fade=len(sym.get('fade_shapes',[])),seconds=round(time.perf_counter()-t,2),
                     primary=len(sym['rows']),error=sym.get('layout_error'),peak_mib=torch.cuda.max_memory_reserved()//2**20)
            print(row,flush=True)
            stats.append(row)
            if sym.get('anonymous_shapes'):
                raw=sym['anonymous_shapes']
                np.savez_compressed(LAB/f'layout-stream-{vod}.npz',points=np.concatenate(raw),
                     offsets=np.cumsum([0]+list(map(len,raw))),start=start,hz=6,vod=vod,layout=sym['shape_layout'])
        finally:pack['frames'].close()
    save(LAB/'layout-stream.json',stats)
    assert [s['layout'] for s in stats]==['discs','triangles','triangles']
    assert all(s['fade']==(s['n'] if s['layout']=='triangles' else 0) for s in stats)


if __name__=='__main__':run()
