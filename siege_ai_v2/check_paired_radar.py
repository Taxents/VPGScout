"""Paired HUD/camera experiment. Isolated output. Validate against previously accepted raw points."""
import json,time,torch,cv2
from .baseline import LAB,APP,digest
from .classic_radar import WEIGHTS
from .gpu_bench import guard
from .radar_observations import save
from .hls_streamer import stream_hls_slice_to_memory,resolve_twitch_hls_url


def fixture():
    folder=APP/'dist'/'runs'/'auto_1658021_atlantico_cf_vs_siege_at_4970'
    data=json.JSONDecoder().raw_decode((folder/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
    detail=json.loads((folder/'camera-control.json').read_text())
    assert data['match_id']==1658021 and data['vod']=='2954983023' and data['model']==digest(WEIGHTS)
    assert data['tracking']['start']==4970 and data['tracking']['fps']==6
    return data,detail


def run():
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(3)
    data,detail=fixture()
    url,_=resolve_twitch_hls_url(data['vod'],prefer_height=720)
    start=time.monotonic()
    def report(stage,pct,msg):
        guard()
        if '00/' in msg:print(msg,flush=True)
    stream=stream_hls_slice_to_memory(url,4970,900,6,extract_audio=False,progress_cb=report,
                                      track_symbols=True,radar_pairs=True)
    try:
        symbols=stream['symbols']
        rows=symbols['rows']
        print('Camera',len(rows),'paired',len(symbols.get('paired',[])),flush=True)
        assert len(rows)==len(detail['live'])==5400
        hits=total=0
        for i,f in enumerate(data['tracking']['frames']):
            for k,x,y,seg,q in f['team']:
                hits+=any(x==u and y==v and k==s for u,v,s,_ in rows[i])
                total+=1
        print('Matched retained positions',hits,total,flush=True)
        assert hits==total
        target=LAB/'paired-radar.npz'
        save(target,symbols['paired'],mid=data['match_id'],vod=data['vod'],start=4970,fps=6,
             live=detail['live'],cuts=detail['cuts'],model=data['model'],track_key=data['track_key'])
        print('Total seconds',round(time.monotonic()-start,2),'Max allocated',torch.cuda.max_memory_allocated(),
              'bytes',target.stat().st_size)
    finally:
        stream['frames'].close()


if __name__=='__main__':run()
