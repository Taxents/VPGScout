"""Run pixel readers on local video. Keep aggregate counts only."""
from pathlib import Path
import json
import cv2
import numpy as np
from .baseline import ROOT,LAB
from .coverage import FrameStore
from .gpu_bench import guard
from . import classic_radar,fast_players
from .pitch_first import Scene,match
from .pixel_evidence import enrich
from .field_registration import DEFAULT
from .anonymous_projection import rectify


def run(path,first,n):
    guard()
    cap=cv2.VideoCapture(str(path))
    store=FrameStore()
    try:
        assert cap.get(5)==30
        cap.set(1,first*5)
        for t in range(n):
            ok,image=cap.read()
            if not ok:break
            store.append(image)
            for _ in range(4):cap.grab()
        cap.release()
        n=len(store)
        from .temporal_radar import TemporalRadar
        from .pair_shapes import infer
        from .pixel_evidence import hud_crop
        from .perspective_radar import probe
        import torch
        net=TemporalRadar().eval().cuda()
        net.load_state_dict(torch.load(Path(__file__).with_name("models")/"pair-triangles-v1.pt",
                                       weights_only=True,map_location="cpu"))
        slanted=probe(store,[True]*n)
        people=fast_players.load()
        bodies=[]
        radar=[]
        for i in range(0,n,12):
            guard()
            batch=store[i:min(n,i+12)]
            bodies.extend(fast_players.detect(people,batch))
            for row in infer(net,[cv2.resize(hud_crop(x,slanted),(224,128)) for x in batch],guard):
                radar.append([[[int(p[0]),int(p[1]),j] for j,p in enumerate(row)
                               if p[side+2]>185][:11] for side in (0,1)])
        # Hold out all player detections and ball coordinates from line fitting.
        s=Scene(radar,[[[],[]] for _ in range(n)],[None]*n,[None]*n,[True]*n,set(),DEFAULT)
        primary=[a+b for a,b in radar]
        values=enrich(s,store)
        checked=aligned=shifted=0
        for t,(scale,o,kind,score) in s.lines.items():
            if not bodies[t] or len(primary[t])<8 or t+12>=n:continue
            pts=rectify(np.array([p[:2] for p in bodies[t]]),DEFAULT["lens"],DEFAULT["ratio"])*scale+o
            checked+=len(pts)
            aligned+=len(match(pts.tolist(),primary[t],2.5))
            shifted+=len(match(pts.tolist(),primary[t+12],2.5))
        values.update(checked=checked,aligned=aligned,shifted=shifted,frames=n,
                      independent_lines=len(s.lines),radar_frames=sum(len(r)>=8 for r in primary))
        print(path.name,values,flush=True)
        return values
    finally:
        cap.release()
        store.close()


if __name__=="__main__":
    cv2.setNumThreads(1)
    jobs=[(ROOT/"ACG-DP video clips"/"02-second-half.mp4",110,420)]
    jobs.extend((p,0,540) for p in sorted((ROOT/"fc27_cv_analytics"/"uploads").glob("*.mp4")))
    out={p.name:run(p,start,count) for p,start,count in jobs}
    (LAB/"pixel-evidence-results.json").write_text(json.dumps(out,indent=2))
