"""Evaluate the flat radar over the public fixture using transient crops."""
import time,torch
from .baseline import LAB,digest,save
from .classic_radar import WEIGHTS,load,detect
from .radar_probe import crops
from .gpu_bench import guard


if __name__=='__main__':
    guard()
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<9*1024**3:
        raise RuntimeError('Needs idle GPU')
    torch.set_num_threads(2)
    import sys
    baseline='--baseline' in sys.argv
    if baseline:
        WEIGHTS=WEIGHTS.with_name('flat-radar-v1.pt')
    net=load('cuda',WEIGHTS)
    frames=crops()
    assert len(frames)==5256
    rows=[]
    t=time.monotonic()
    for i in range(0,len(frames),24):
        if i%240==0:guard()
        rows.extend(detect(net,frames[i:i+24]))
    print(len(rows),time.monotonic()-t)
    output='symbols-v1.json' if baseline else 'symbols-1658021.json'
    save(LAB/output,dict(vod='2954983023',match_id=1658021,start=4986,fps=6,
        seconds=time.monotonic()-t,weights=digest(WEIGHTS),rows=rows))
