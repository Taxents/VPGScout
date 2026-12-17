"""Streaming comparison scanner for two observed Clubs HUD geometries."""
from .hud_geometry import strip,landmarks,classify,normalize


class RegisteredScanner:
    """Supply infer(images) returning one row per interior triplet centre."""
    def __init__(self,infer,batch=48):
        if batch<1:raise ValueError('Expected positive batch size')
        self.infer=infer
        self.batch=batch
        self.evidence=[]
        self.states=[]
        self.rows=[]
        self.pending=[]
        self.closed=False

    def append(self,frame,*,wide=False,cut=False):
        if self.closed:raise RuntimeError('Scanner already finished')
        if cut:self.flush(final=True)
        im=frame.copy() if wide else strip(frame)
        self.evidence.append(landmarks(im))
        self.pending.append(im)
        if len(self.pending)>=self.batch+6:self.flush()

    def flush(self,final=False):
        if not self.pending or (not final and len(self.pending)<self.batch+6):return
        n=len(self.pending)
        modes=classify(self.evidence[-n:])
        # Two samples of landmark context, one for temporal inference.
        lo=n-(len(self.evidence)-len(self.rows))
        hi=n if final else n-3
        start=lo
        while start<hi:
            end=start+1
            while end<hi and modes[end]==modes[start]:end+=1
            indices=[max(0,start-1),*range(start,end),min(n-1,end)]
            if modes[indices[0]]!=modes[start]:indices[0]=start
            if modes[indices[-1]]!=modes[start]:indices[-1]=end-1
            # Unknown states use the normal reference solely for recovery tests.
            ims=[normalize(self.pending[i],modes[start] or 1) for i in indices]
            results=list(self.infer(ims))
            if len(results)!=end-start:raise ValueError('Missing temporal observations')
            self.rows.extend(results)
            self.states.extend(modes[start:end])
            start=end
        if final:self.pending.clear()
        else:del self.pending[:-6]

    def finish(self):
        self.flush(final=True)
        self.closed=True
        return self.rows,self.states,self.evidence

