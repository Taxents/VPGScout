"""Private single-broadcast trial with the original 720p queue compression."""
from contextlib import closing
import time,torch,numpy as np,cv2,json
from .adapt_temporal import crops,guard,resolve_twitch_hls_url
from .baseline import LAB,save
from .coverage import FrameStore
from .solo_radar import scan


def run():
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(2)
    vod='2953157619'
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    folder=next((LAB/'opposing-integrated').glob('auto_1664581*'))
    d=json.loads((folder/'camera-control.json').read_bytes())
    assert d['offset']==1480 and d['fps']==6 and d['match_id']==1664581
    start=time.perf_counter()
    with closing(FrameStore()) as store:
        for i,frame in enumerate(crops(url,1480,1014,hz=6,full=True)):
            if not i%900:print(i,flush=True)
            store.append(frame)
        t=time.perf_counter()
        rows=[]
        out=scan(store,d['live'][:len(store)],d['cuts'],guard,record=rows)
        assert out
        elapsed=time.perf_counter()-t
        np.savez_compressed(LAB/'solo-compressed.npz',points=np.concatenate(rows),
            offsets=np.cumsum([0]+[len(r) for r in rows]),vod=vod,start=1480,hz=6)
    stats=dict(seconds=elapsed,total_s=time.perf_counter()-start,**{k:v for k,v in out.items() if k!='frames'})
    print(stats)
    save(LAB/'solo-worker.json',stats)


if __name__=='__main__':run()
