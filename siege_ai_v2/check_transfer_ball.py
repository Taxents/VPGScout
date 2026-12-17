"""Paired VPG transfer screen. Only temporary review crops, no player-stat updates."""
import math
import cv2,numpy as np
from .baseline import LAB
from .ball_data import read
from .gpu_bench import guard
from .hls_streamer import stream_hls_slice_to_memory,resolve_twitch_hls_url


def source():
    reports=[read(k+'-screen.json') for k in ('live','trial')]
    details=[read(s['folder']+'/camera-control.json') for s in reports]
    for s,d in zip(reports,details):
        if (s['source']!='2954983023' or s['match_id']!=1658021 or d['offset']!=4970 or
            d['fps']!=6 or len(d['ball'])!=5400 or d['live']!=details[0]['live']):
            raise ValueError('Different source')
    return details


def changed(a,b):
    return [i for i,p in enumerate(a) if p and (not b[i] or math.dist(p[:2],b[i][:2])>4)]


def panels():
    guard()
    a,b=[d['ball'] for d in source()]
    url,_=resolve_twitch_hls_url('2954983023',prefer_height=720)
    store=stream_hls_slice_to_memory(url,4970,900,6,extract_audio=False)['frames']
    try:
        if len(store)!=5400:raise ValueError('Incomplete sample')
        for label,old,new in [('added',a,b),('removed',b,a)]:
            indices=changed(new,old)
            tiles=[]
            for i in indices:
                x,y,_=new[i]
                img=cv2.resize(store[i],(960,540),interpolation=cv2.INTER_AREA)
                region=cv2.copyMakeBorder(img,24,24,28,28,cv2.BORDER_CONSTANT)[y:y+48,x:x+56]
                tile=np.zeros((114,112,3),np.uint8)
                tile[:96]=cv2.resize(region,(112,96),interpolation=cv2.INTER_NEAREST)
                tile[0:4,56]=tile[92:96,56]=tile[48,:4]=tile[48,108:]=(0,255,255)
                cv2.putText(tile,str(i),(14,111),0,.49,(230,230,230))
                tiles.append(tile)
            tiles.extend([np.zeros_like(tiles[0])]*(-len(tiles)%10))
            sheet=np.vstack([np.hstack(tiles[i:i+10]) for i in range(0,len(tiles),10)])
            if not cv2.imwrite(str(LAB/f'check-ball-{label}.png'),sheet):raise OSError()
            print(label,len(indices))
        for i in [491,3358,5111]:
            x,y=b[i][:2]
            x,y=min(850,max(x,110)),min(460,max(y,90))
            clips=[cv2.resize(store[j],(960,540),interpolation=cv2.INTER_AREA)[y-90:y+80,x-110:x+110] for j in range(i-5,i+5)]
            if not cv2.imwrite(str(LAB/f'check-ball-{i}.png'),np.vstack((np.hstack(clips[:5]),np.hstack(clips[5:])))):raise OSError()
    finally:store.close()


def scores():
    """Replay the same primary peaks to isolate HUD false positives across broadcasts."""
    from .ball_hud import plus_score
    from .lineup_report import save_evidence
    guard()
    a,b=source()
    url,_=resolve_twitch_hls_url('2954983023',prefer_height=720)
    store=stream_hls_slice_to_memory(url,4970,900,6,extract_audio=False)['frames']
    try:
        if len(store)!=5400:raise ValueError('Incomplete sample')
        hits=[]
        for i,p in enumerate(a['ball']):
            if not p:continue
            if i%120==0:guard()
            img=cv2.resize(store[i],(960,540),interpolation=cv2.INTER_AREA)
            q=plus_score(img,*p[:2])
            if q>=.57:hits.append([i,round(q,4)])
        save_evidence(LAB/'contact-trial'/'transfer-hud.json',hits)
        print(hits)
    finally:store.close()


if __name__=='__main__':
    import sys
    if '--scores' in sys.argv:scores()
    else:panels()

