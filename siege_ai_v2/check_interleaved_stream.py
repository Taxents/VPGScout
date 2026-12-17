from .check_paired_radar import fixture,guard,torch,cv2,resolve_twitch_hls_url,time,LAB,stream_hls_slice_to_memory
from .baseline import save,digest
from .radar_observations import read
from pathlib import Path
import numpy as np


def run():
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(2)
    data,detail=fixture()
    url,_=resolve_twitch_hls_url(data['vod'],prefer_height=720)
    t=time.perf_counter()
    def report(stage,pct,msg):
        guard()
        if '000/' in msg:print(msg,flush=True)
    pack=stream_hls_slice_to_memory(url,4970,900,6,extract_audio=False,progress_cb=report,
                                    track_symbols=True,radar_pairs=True,interleaved=True)
    try:
        elapsed=time.perf_counter()-t
        symbols=pack['symbols']
        rows=symbols['interleaved']
        raw=read(LAB/'paired-radar.npz',data,detail)
        assert len(rows)==10800 and len(pack['frames'])==5400
        assert all(np.array_equal(a,b) for a,b in zip(raw,symbols['paired'],strict=True))
        sha=digest(Path(__file__).with_name('models')/'disc-witness-v1.pt')
        np.savez_compressed(LAB/'interleaved.npz',points=np.concatenate(rows),offsets=np.cumsum([0]+list(map(len,rows))),
                            model=sha,vod=data['vod'],track_key=data['track_key'])
        result=dict(seconds=elapsed,samples=len(rows),peaks=sum(map(len,rows)),
                    reserved_mib=torch.cuda.max_memory_reserved()//2**20,sha=sha)
        print(result)
        save(LAB/'interleaved-stream.json',result)
    finally:pack['frames'].close()


if __name__=='__main__':run()
