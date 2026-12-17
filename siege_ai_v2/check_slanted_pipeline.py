"""Exercise automatic HUD routing with the existing camera screening pass."""
import time,cv2,torch
from .baseline import LAB,save
from .ball_data import read
from .camera_comparison import Comparison
from .camera_screen import screen
from .coverage import FrameStore
from .gpu_bench import guard,decode_halves
from .check_anonymous_projection import agreement


def run():
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(3)
    spec=read('pilot.json')
    folder=LAB/'slanted-1653934'
    start=time.monotonic()
    trial=Comparison(LAB/'radar-fade.pt')
    store=FrameStore()
    try:
        stream=decode_halves(store)
        print('Decoded',len(store),flush=True)
        summary=screen(store,stream['period_starts'],6,1653934,spec['kit_order'],('ACG','DP'),
                      '2-1',spec['roster'],'auto',folder,comparison=trial)
    finally:
        store.close()
    wall=time.monotonic()-start
    d=trial.result
    assert d['slanted'] and len(d['positions'])==summary['frames']
    assert d['perspective']['stop']==stream['period_starts'][1]
    save(folder/'camera-projections.json',d)
    results=dict(seconds=wall,frames=len(d['positions']),fitted=d['fitted'],model=d['perspective'],
                 live=d['live'],projected=sum(map(len,d['positions'])),supported=sum(map(bool,d['positions'])),
                 comparison=agreement(d['positions'],trial.rows,d['accepted'],stream['period_starts'][1],8))
    print(results,flush=True)
    save(folder/'summary.json',results)


if __name__=='__main__':run()
