"""Independent red triangle broadcast. Compare shape models on identical crops."""
from .check_nexo_holdout import *
from .temporal_radar import TemporalRadar
from .pair_shapes import infer
from .classic_radar import load as classic,detect
from .adapt_temporal import crops
from .lobby import roster
from .coverage import board_position,read_board,score_digits
from rapidocr_onnxruntime import RapidOCR

VOD='2954983539'
MID=1654206
START=3043
SECONDS=1060
MODELS=Path(__file__).with_name('models')
FILES={'tri':MODELS/'pair-triangles-v1.pt','disc':MODELS/'pair-discs-v1.pt',
       'synth':LAB/'radar-colour-discs.pt','fade':MODELS/'transparent-triangles-v1.pt'}


def run():
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(2)
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    with closing(read()) as conn:
        fixture=dict(conn.execute('SELECT * FROM fixtures WHERE match_id=?',(MID,)).fetchone())
        teams=[fixture['home_team'],fixture['away_team']]
        players=roster(conn,MID,teams)
        assert len(players)==22 and not fixture['is_forfeit']
        handles={uid:{k:v for k,v in zip(vpg_handles.FIELDS,fields) if v}
                 for uid,*fields in conn.execute('select vpg_user_id,xbox,psn,origin from vod_gaming_handles')}
        card=lobby.probe(url,START,players,guard,lambda:handles)
    print('Lobby',[(s['role'],s['uid'],s['exact_reads']) for s in card['slots']] if card else None,flush=True)
    nets={}
    for name,file in FILES.items():
        net=TemporalRadar()
        net.load_state_dict(torch.load(file,map_location='cpu',weights_only=True))
        nets[name]=net.to('cuda',memory_format=torch.channels_last).eval()
    flat=classic('cuda')
    records={name:[] for name in [*nets,'classic']}
    batch=[]
    def flush():
        for name,net in nets.items():
            records[name].extend(infer(net,batch,guard)[1:-1])
        for i in range(1,len(batch)-1,24):
            detect(flat,batch[i:min(i+24,len(batch)-1)],observations=records['classic'])
        del batch[:-2]
    t=time.perf_counter()
    from .coverage import FrameStore
    frames=FrameStore()
    try:
        for i,im in enumerate(crops(url,START,SECONDS,hz=6,full=True,preroll=True)):
            if i%600==0:print(i,round(time.perf_counter()-t,1),flush=True)
            frames.append(im)
            p=im[566:694,528:752].copy()
            if not batch:batch.append(p)
            batch.append(p)
            if len(batch)==98:flush()
        if len(batch)>1:
            batch.append(batch[-1])
            flush()
        ingest,coverage=inspect_broadcast(frames,6,VOD,*teams,progress=lambda *_:guard())
        print(coverage['scoreboard'],coverage['last_score'],coverage['clock_complete'],flush=True)
        data=dict(mid=MID,vod=VOD,start=START,hz=6,live=ingest.live_frame_mask,cuts=ingest.cut_frames)
        for label,rows in records.items():
            assert len(rows)==len(frames)
            data[label]=np.concatenate(rows)
            data[label+'_offsets']=np.cumsum([0]+list(map(len,rows)))
            counts=np.array([[(row[:,k]>=160).sum() for k in (2,3,4)] for row,ok in zip(rows,ingest.live_frame_mask) if ok])
            print(label,np.median(counts,axis=0),counts.mean(axis=0).round(2),flush=True)
        np.savez_compressed(LAB/'disc-holdout.npz',**data)
        save(LAB/'disc-holdout.json',dict(mid=MID,vod=VOD,start=START,teams=teams,
                    expected=[fixture['home_score'],fixture['away_score']],coverage=coverage,frames=len(frames),
                    seconds=time.perf_counter()-t,peak_mib=torch.cuda.max_memory_reserved()//2**20,lobby=card))
    finally:frames.close()


if __name__=='__main__':run()
