"""Convert centres on the observed 3D radar to the same units as the flat HUD."""
import cv2,numpy as np

# 256 x 160 search window centred on 640,630 at 720p. Pitch edges, excluding UI.
SOURCE=np.float32([[35,26],[220,26],[249,132],[6,132]])
TARGET=np.float32([[14,11],[208,11],[208,117],[14,117]])
INVERSE=cv2.getPerspectiveTransform(SOURCE,TARGET)


def normalize(row,reference=False):
    if not len(row):return row.astype(float)
    out=row.astype(float)
    if reference:
        out[:,:2]-=[16,16]
    else:
        out[:,:2]=cv2.perspectiveTransform(out[None,:,:2].copy(),INVERSE)[0]
    x,y=out[:,:2].T
    return out[(x>=12)&(x<=210)&(y>=9)&(y<=119)]



def disc_support(rows,live,cuts,stop):
    """Separate weak red or blue discs from background using local colour and motion."""
    from .hud_recovery import links
    if len(rows)!=len(live):raise ValueError('Different live mask')
    cuts=set(cuts)
    if not 0<stop<=len(rows):raise ValueError('Missing calibration interval')
    if any(r.dtype.kind!='f' for r in rows):raise ValueError('Expected normalized coordinates')
    # Estimate disc colour from high-score peaks in the calibration interval only.
    strong=[r[r[:,3]>=215,10:13] for i,r in enumerate(rows[:stop]) if live[i]]
    if not strong or sum(map(len,strong))<100:return [r[:,3]>=215 for r in rows]
    colours=np.vstack(strong).astype(float)
    redness=colours[:,2]-colours[:,0]
    direction=np.sign(np.median(redness))
    if (redness*direction>4).mean()<.75:return [r[:,3]>=215 for r in rows]
    channel=12 if direction>0 else 10
    other=10 if direction>0 else 12
    candidates=[]
    valid=[]
    for i,r in enumerate(rows):
        q=r[:,3]
        contrast=r[:,channel]-r[:,11]
        hue=r[:,channel]-r[:,other]
        mask=(q>=215)|((q>=125)&(contrast>=7)&(hue>=4))
        idx=np.flatnonzero(mask) if live[i] else np.array([],int)
        candidates.append(idx)
        valid.append(q>=215)
    previous={}
    for i in range(1,len(rows)):
        a,b=candidates[i-1:i+1]
        current={} if i in cuts else dict(links(rows[i-1][a],rows[i][b]))
        for u,v in previous.items():
            if v not in current:continue
            j=a[v]
            if valid[i-1][j]:continue
            x=rows[i-2][candidates[i-2][u]]
            y=rows[i-1][j]
            z=rows[i][b[current[v]]]
            if max(x[3],y[3],z[3])>=170 and np.linalg.norm(x[:2]+z[:2]-2*y[:2])<=4:
                valid[i-1][j]=True
        previous=current
    return [mask if mask.sum()<=11 else r[:,3]>=215 for r,mask in zip(rows,valid)]



def patch(frame):
    h,w=frame.shape[:2]
    region=frame[round(h*550/720):round(h*710/720),round(w*490/1280):round(w*790/1280)]
    return cv2.resize(region,(300,160),interpolation=cv2.INTER_AREA)


def edges(im):
    y=np.arange(31,128)
    x=np.rint(56.5-(y-26)*.28).astype(int)
    g=im[:,:,1].astype(np.int16)
    return [int(np.median(g[y,z-5*sign]-g[y,z+5*sign])) for z,sign in ((x,1),(299-x,-1))]


def probe(store,live):
    indices=np.flatnonzero(live)
    if len(indices)<24:return False
    sample=indices[np.linspace(0,len(indices)-1,min(len(indices),64),dtype=int)]
    strengths=[min(edges(patch(store[int(i)]))) for i in sample]
    return bool(np.mean(np.array(strengths)>=5)>=.45 and np.percentile(strengths,80)>=14)


class PerspectiveScanner:
    def __init__(self,infer):
        self.infer=infer
        self.pending=[]
        self.rows=[]
        self.evidence=[]

    def append(self,frame,cut=False):
        if cut:self.flush()
        im=patch(frame)
        self.evidence.append(edges(im))
        crop=im[:,22:278].copy()
        if not self.pending:self.pending.append(crop)
        self.pending.append(crop)
        if len(self.pending)==26:
            self.rows.extend(self.infer(self.pending,bounds=(5,250,20,138)))
            del self.pending[:-2]

    def flush(self):
        if self.pending:
            self.rows.extend(self.infer(self.pending+[self.pending[-1]],bounds=(5,250,20,138)))
            self.pending.clear()

    def finish(self):
        self.flush()
        if len(self.rows)!=len(self.evidence):raise ValueError('Missing radar samples')
        # Require both sloping edges. Avoid registering camera-only footage during replays.
        states=[int(min(pair)>=2) for pair in self.evidence]
        return [normalize(r) for r in self.rows],states,self.evidence

