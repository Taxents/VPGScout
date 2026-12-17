"""Camera marker and selected-player observations. Keep numerical evidence only."""
from .adapt_temporal import guard,crops,resolve_twitch_hls_url
from .baseline import LAB,save
from .fast_players import detect,load
from .overhead import marker
import cv2,torch,time
from .star_identity import gold


def run():
    from rapidocr_onnxruntime import RapidOCR
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,use_angle_cls=False)
    net=load()
    vod='2953157619'
    url,_=resolve_twitch_hls_url(vod,prefer_height=720)
    t=time.perf_counter()
    observations=[]
    hud=[]
    batch=[]
    def flush():
        for im,people in zip(batch,detect(net,batch),strict=True):
            i=len(observations)
            row=[]
            for x,y,h,q in people:
                mark=marker(im,x,y,h)
                if mark:
                    k,v,u,w=mark
                    row.append([k,v,x,y,h,u,w,gold(im,u,w)])
            if i%60==24 or i in (142,144,146,148):
                parts=[im[489:506,46:137],im[31:46,741:862]]
                lines=ocr.text_recognizer([cv2.resize(p,None,fx=3,fy=3,interpolation=cv2.INTER_CUBIC) for p in parts])[0]
                hud.append([i,[[s,round(float(q),3)] for s,q in lines]])
            observations.append(row)
        batch.clear()
    for i,im in enumerate(crops(url,1480,1014,hz=6,full=True)):
        batch.append(cv2.resize(im,(960,540),interpolation=cv2.INTER_AREA))
        if len(batch)==12:flush()
        if i%600==0:print(i,round(time.perf_counter()-t,1),flush=True)
    if batch:flush()
    assert len(observations)==6084
    save(LAB/'star-capture.json',dict(vod=vod,start=1480,fps=6,mid=1664581,hud=hud,rows=observations,
            seconds=time.perf_counter()-t))


if __name__=='__main__':run()
