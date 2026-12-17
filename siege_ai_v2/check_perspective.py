"""Evaluate the slanted Clubs minimap on both local VPG halves. No footage writes."""
import cv2,numpy as np,torch,json,time
from .baseline import LAB,digest,save
from .gpu_bench import guard,decode_halves
from .fast_players import detect,load,MODEL
from .stage3_tracker import DinoV2ReIDExtractor,UnsupervisedKitClassifier
from .temporal_radar import TemporalRadar
from .check_temporal import measure


def run():
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    d=json.loads((LAB/'gpu-auto-kit'/'camera-control.json').read_text())
    assert d['match_id']==1653934 and d['fps']==6
    cuts=set(d['cuts'])
    weights=LAB/'radar-fade.pt'
    radar=TemporalRadar()
    radar.load_state_dict(torch.load(weights,map_location='cpu',weights_only=True))
    radar.to('cuda',memory_format=torch.channels_last).eval()
    net=load()
    kit=UnsupervisedKitClassifier()
    bodies=[]
    markers=[]
    signatures=[]
    ims=[]
    pending=[]
    start=time.monotonic()

    def flush():
        for im,people in zip(ims,detect(net,ims),strict=True):
            group=[]
            for x,y,h,q in people:
                r=max(4,round(h*.26))
                patch=im[max(0,y-h):y,max(0,x-r):x+r]
                lab=DinoV2ReIDExtractor._kit_lab6(patch).astype(np.float32)
                kit.observe(lab,x)
                group.append([x,y,h,q,lab])
            bodies.append(group)
        ims.clear()

    def finish_segment():
        if pending:
            markers.extend(measure(radar,pending+[pending[-1]],bounds=(5,250,20,138)))
            pending.clear()

    class Capture:
        def __len__(self):return len(signatures)
        def append(self,im):
            i=len(self)
            if i in cuts:finish_segment()
            if i%600==0:print(i,time.monotonic()-start,flush=True)
            ims.append(cv2.resize(im,(960,540),interpolation=cv2.INTER_AREA))
            if len(ims)==8:flush()
            patch=im[550:710,490:790]
            # Contrast across the slanted left and right edges.
            y=np.arange(31,128)
            x=np.rint(56.5-(y-26)*.28).astype(int)
            g=patch[:,:,1].astype(np.int16)
            signatures.append([float(np.median(g[y,z-5*sign]-g[y,z+5*sign]))
                               for z,sign in ((x,1),(299-x,-1))])
            crop=patch[:,22:278].copy()
            if not pending:pending.append(crop)
            pending.append(crop)
            if len(pending)==26:
                markers.extend(measure(radar,pending,bounds=(5,250,20,138)))
                del pending[:-2]
    result=decode_halves(Capture())
    flush()
    finish_segment()
    assert len(bodies)==len(markers)==len(d['live'])
    cv2.setRNGSeed(1973)
    kit.fit()
    for row in bodies:
        for p in row:
            side,confidence=kit.predict(p.pop())
            p.extend([{'HOME':0,'AWAY':1}.get(side,-1),round(float(confidence),3)])
    save(LAB/'perspective-feet.json',dict(rows=bodies,weights=digest(MODEL),
        periods=result['period_starts'],seconds=time.monotonic()-start))
    np.savez_compressed(LAB/'perspective-radar.npz',points=np.concatenate(markers),
        offsets=np.cumsum([0]+[len(r) for r in markers]),evidence=signatures,model=digest(weights))
    print(len(markers),result['period_starts'],time.monotonic()-start)


if __name__=='__main__':run()
