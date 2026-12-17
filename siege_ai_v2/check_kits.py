"""Paired kit and scoreboard check. Reuse public source offsets. Keep numerical summaries only."""
import cv2,torch
from .baseline import LAB,save
from .gpu_bench import guard
from .check_openings import VOD,CASES
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .coverage import inspect_broadcast,FrameStore
from .fast_players import detect,load
from .stage3_tracker import DinoV2ReIDExtractor,UnsupervisedKitClassifier
from .kit_evidence import assignment
from .ball_data import frames


def measure(store,clubs,tags,net):
    guard()
    cv2.setRNGSeed(1973)
    ing,cov=inspect_broadcast(store,6,VOD,*clubs,tags)
    kit=UnsupervisedKitClassifier()
    for i in range(0,len(store),8):
        packed=[cv2.resize(store[j],(960,540),interpolation=cv2.INTER_AREA)
                for j in range(i,min(i+8,len(store))) if ing.live_frame_mask[j]]
        for img,row in zip(packed,detect(net,packed),strict=True):
            for x,y,h,q in row:
                r=max(4,round(h*.26))
                kit.observe(DinoV2ReIDExtractor._kit_lab6(img[max(0,y-h):y,max(0,x-r):x+r]),x)
    kit.fit()
    decision=assignment(kit,cov['kit_swatches'])
    result=dict(tags=cov['scoreboard'],swatches=cov['kit_swatches'],decision=decision)
    if decision['status']=='provisional':
        if decision['flip']:kit.flip_teams()
        result['home_lighter']=bool(kit.home_lab[0]>kit.away_lab[0])
    return result


def check():
    guard()
    torch.set_num_threads(3)
    cv2.setNumThreads(1)
    net=load()
    result=[]
    store=FrameStore()
    try:
        for i,img in frames(1,range(96,276)):
            store.append(cv2.resize(img,(1280,720),interpolation=cv2.INTER_AREA))
        result.append(dict(mid=1653934,start=16,**measure(store,['ACG PCS','DP ESPORT'],('ACG','DP'),net)))
        print(result[-1],flush=True)
    finally:store.close()
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    for mid,base,clubs,tags in CASES:
        guard()
        store=stream_hls_slice_to_memory(url,base+16,30,target_fps=6,extract_audio=False)['frames']
        try:
            result.append(dict(mid=mid,start=base+16,vod=VOD,**measure(store,clubs,tags,net)))
            print(result[-1],flush=True)
        finally:store.close()
    save(LAB/'kit-checks.json',result)


if __name__=='__main__':check()
