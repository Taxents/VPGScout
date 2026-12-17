"""Cross-check selected movement windows against fresh public source reads. No video saved."""
import cv2,numpy as np
from .ball_data import read
from .baseline import LAB
from .classic_radar import crop
from .lineup_tracking import make_report
from .movement import movement_windows
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from .gpu_bench import guard


def check():
    guard()
    cv2.setNumThreads(1)
    info=read('lobby-1658021.json')
    sym=read('symbols-1658021.json')
    if info['vod']!=sym['vod'] or info['match_id']!=sym['match_id'] or sym['fps']!=6:
        raise ValueError('Different source')
    report=make_report(sym['rows'],6,info['lobby'],info['players'],sym['start'])
    frames=report['frames']
    windows=movement_windows(frames,6,[11,10,14])
    url,_=resolve_twitch_hls_url(sym['vod'],prefer_height=720)
    output=[]
    for symbol,start in [(11,259),(11,3943),(10,1282),(10,5099),(14,1409),(14,4904)]:
        guard()
        window=next(w for w in windows if w['start']==start and w['symbol']==symbol)
        seek=int(sym['start']+start//6)
        store=stream_hls_slice_to_memory(url,seek,4,target_fps=6,extract_audio=False)['frames']
        try:
            images=[]
            for j in (0,3,6,9,12):
                image=crop(store[start%6+j]).copy()
                k,x,y,seg,q=next(p for p in frames[start+j]['team'] if p[0]==symbol)
                cv2.circle(image,(x,y),8,(0,245,255),1)
                cv2.putText(image,str(start+j),(3,10),0,.32,(255,255,255),1)
                images.append(image)
            output.append(np.hstack(images))
            print(seek,window,flush=True)
        finally:
            store.close()
    cv2.imwrite(str(LAB/'movement-check.png'),np.vstack(output))

if __name__=='__main__':check()
