"""Recheck both automatic passages with the queue's real compressed frame representation."""
from contextlib import closing
import json,time,torch,cv2
from .adapt_temporal import guard,crops,resolve_twitch_hls_url
from .baseline import LAB,save
from .coverage import FrameStore
from .pair_worker import intervals,compare,render


def run():
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(1)
    page=next((LAB/'opposing-integrated').glob('auto_1664581*/pair-review.html'))
    info=json.JSONDecoder().raw_decode(page.read_text(encoding='utf8').split('const data=')[1])[0]
    primary,alt=[resolve_twitch_hls_url(v['vod'],prefer_height=720)[0] for v in info['views']]
    previous=info.pop('windows')
    start=time.perf_counter()
    with closing(FrameStore()) as store:
        index={}
        for t,other in intervals(info):
            for i,frame in enumerate(crops(primary,t,32,hz=6,full=True,preroll=True)):
                index[int(t*6)+i]=len(store)
                store.append(frame)
        class Sparse:
            def __len__(self):return max(index)+1
            def __getitem__(self,i):return store[index[i]]
        result=compare(info,Sparse(),0,6,alt,guard)
    seconds=time.perf_counter()-start
    stats=[]
    for old,w in zip(previous,result['windows'],strict=True):
        assert old['start']==w['start'] and old['alternate']==w['alternate']
        s=w.get('shapes')
        print(w['start'],w.get('shape_error'),s and s['controls'],flush=True)
        if not s:continue
        n=[sum(map(len,row)) for row in s['rows']]
        stats.append(dict(start=w['start'],controls=s['controls'],total=sum(n),complete=n.count(22),
                          at_least_16=sum(v>=16 for v in n),empty=n.count(0)))
    save(LAB/'shape-worker-evidence.json',dict(stats=stats,seconds=seconds))
    save(LAB/'shape-worker.json',result)
    render(result,LAB/'shape-review.html')
    assert len(stats)==2


if __name__=='__main__':run()
