"""Independent match test of 6 Hz primary and fade reader on one public archive."""
from contextlib import closing
from pathlib import Path
import sys,time,json,torch,cv2,numpy as np
from .baseline import LAB,read,save,digest
from .gpu_bench import guard
from . import lobby,vpg_handles
from .coverage import inspect_broadcast
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .solo_radar import build

VOD='2952239231'


def capture(mid,offset,duration):
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(2)
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    with closing(read()) as conn:
        fixture=dict(conn.execute('SELECT * FROM fixtures WHERE match_id=?',(mid,)).fetchone())
        teams=[fixture['home_team'],fixture['away_team']]
        players=lobby.roster(conn,mid,teams)
        assert len(players)==22 and not fixture['is_forfeit']
        handles={uid:{k:v for k,v in zip(vpg_handles.FIELDS,fields) if v}
                 for uid,*fields in conn.execute('select vpg_user_id,xbox,psn,origin from vod_gaming_handles')}
        card=lobby.probe(url,offset,players,guard,lambda:handles)
    print('Lobby',[(s['role'],s['uid'],s['exact_reads']) for s in card['slots']] if card else None,flush=True)
    t=time.perf_counter()
    def report(stage,pct,msg):
        guard()
        if '000/' in msg:print(msg,flush=True)
    pack=stream_hls_slice_to_memory(url,offset,duration,6,extract_audio=False,progress_cb=report,
                                    track_symbols=True,radar_pairs=True)
    try:
        seconds=time.perf_counter()-t
        symbols=pack['symbols']
        print('stream',seconds,list(symbols.keys()),flush=True)
        frames=pack['frames']
        ingest,coverage=inspect_broadcast(frames,6,VOD,*teams,progress=report)
        print('coverage',coverage['scoreboard'],coverage['last_score'],coverage['clock_complete'],flush=True)
        raw,extra=symbols.get('anonymous_shapes'),symbols.get('fade_shapes')
        if not raw or not extra:raise ValueError('Different HUD or no second reader')
        assert len(raw)==len(extra)==len(frames)
        records=dict(start=offset,hz=6,vod=VOD,mid=mid,live=ingest.live_frame_mask,cuts=ingest.cut_frames)
        for label,rows in [('raw',raw),('extra',extra)]:
            records[label]=np.concatenate(rows)
            records[label+'_offsets']=np.cumsum([0]+list(map(len,rows)))
        np.savez_compressed(LAB/f'holdout-{mid}.npz',**records)
        result=dict(mid=mid,vod=VOD,start=offset,duration=duration,teams=teams,
                    expected=[fixture['home_score'],fixture['away_score']],coverage=coverage,frames=len(raw),
                    stream_seconds=seconds,peak_mib=torch.cuda.max_memory_reserved()//2**20,
                    lobby=card)
        for mode,aux in [('base',None),('fade',extra)]:
            out=build(raw,ingest.live_frame_mask,ingest.cut_frames,extra=aux)
            if not out:raise ValueError('Unsupported layout')
            result[mode]={k:v for k,v in out.items() if k not in ('frames','ball')}
            print(mode,result[mode],flush=True)
        save(LAB/f'holdout-{mid}.json',result)
    finally:pack['frames'].close()


def load(mid):
    arr=np.load(LAB/f'holdout-{mid}.npz')
    assert arr['mid']==mid and arr['vod']==VOD and arr['hz']==6
    raw,extra=[np.split(arr[k],arr[k+'_offsets'][1:-1]) for k in ('raw','extra')]
    return raw,extra,arr['live'].tolist(),arr['cuts'].tolist(),int(arr['start'])


if __name__=='__main__':capture(*map(int,sys.argv[1:]))
