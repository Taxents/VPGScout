"""One real HLS pass with two readers. Reuse an archived camera report."""
from .baseline import LAB,save,digest
from .gpu_bench import guard
from .check_star_identity import page
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .lineup_report import write_report
from .train_seven import OUTPUT,MODEL,VOD
import time,torch,cv2,json,numpy as np


def run():
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(2)
    assert digest(MODEL.with_name('seven-triangles-v1.pt'))==digest(OUTPUT)
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    t=time.perf_counter()
    def report(stage,pct,msg):
        guard()
        if '00/' in msg:print(msg,flush=True)
    pack=stream_hls_slice_to_memory(url,1480,1014,6,extract_audio=False,progress_cb=report,
                                    track_symbols=True,radar_pairs=True)
    try:
        symbols=pack['symbols']
        elapsed=time.perf_counter()-t
        assert 'fade_shapes' in symbols,symbols.get('fade_error')
        old=np.load(LAB/'solo-stream.npz')
        n=len(pack['frames'])
        assert n==6084
        raw=symbols['anonymous_shapes']
        assert np.array_equal(old['points'],np.concatenate(raw)) and np.array_equal(old['offsets'],np.cumsum([0]+list(map(len,raw))))
        extra=symbols['fade_shapes']
        assert len(extra)==n
        from .score_seven import read as records
        reference=records('seven-noir')
        active=sum(1 for a,b in zip(extra,reference) if len(a) and not np.array_equal(a,b[b[:,2]>=155]))
        print('Nonempty batches with mismatched predictions',active,flush=True)
        assert not active
        np.savez_compressed(LAB/'seven-stream.npz',points=np.concatenate(extra),offsets=np.cumsum([0]+list(map(len,extra))),
                            model=digest(OUTPUT),vod=VOD,start=1480,hz=6)
    finally:pack['frames'].close()
    guard()
    report_cache(raw,extra,n,elapsed,torch.cuda.max_memory_reserved()//2**20)


def report_cache(raw,extra,n,elapsed,reserved):
    folder=next((LAB/'star-integrated').glob('auto_1664581*'))
    d=json.loads((folder/'camera-control.json').read_bytes())
    original=page(folder/'lineup.html')
    assert original['vod']==VOD and len(d['live'])==n+1 and not d['live'][-1]
    raw.append(np.empty((0,13),np.uint8))
    extra.append(np.empty((0,3),np.uint8))
    dest=LAB/'seven-review'
    dest.mkdir(exist_ok=True)
    save(dest/'camera-control.json',d)
    t=time.perf_counter()
    summary=write_report(dest,d['match_id'],original['clubs'],[],None,
        dict(rows=[],anonymous_shapes=raw,fade_shapes=extra),6,1480,'https://www.twitch.tv/videos/'+VOD,
        d['live'],original['camera'],d['cuts'])
    compile_s=time.perf_counter()-t
    data=page(dest/'lineup.html')
    ref=page(LAB/'weak-review.html')
    assert data['control']==original['control'] and data['solo']['ball']==ref['solo']['ball']
    assert data['tracking'] is None and not data['solo']['analysis_eligible']
    for f,g in zip(ref['solo']['frames'],data['solo']['frames'],strict=True):
        assert g[1]==f[1]
        assert {(x,y,q) for x,y,k,q in f[0]}<={(x,y,q) for x,y,k,q in g[0]}
        assert len(g[0])<=11
    result=dict(stream_seconds=elapsed,report_seconds=compile_s,frames=n,
                reserved_mib=reserved,summary=summary['anonymous_radar'])
    print(result)
    save(LAB/'seven-stream.json',result)


if __name__=='__main__':
    import sys
    if '--cache' in sys.argv:
        from .score_seven import read
        saved=json.loads((LAB/'seven-stream.json').read_bytes())
        report_cache(read('solo-stream'),read('seven-stream'),saved['frames'],saved['stream_seconds'],saved['reserved_mib'])
    else:run()
