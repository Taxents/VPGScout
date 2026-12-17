"""Bounded camera evidence on existing live batches. No additional video decode."""
import hashlib,json
import cv2
import torch

from .baseline import digest
from .camera_ball import load,candidates,WEIGHTS,WIDTH,HEIGHT
from .camera_control import analyze
from .observations import controller_icons

MODEL=WEIGHTS.with_name('camera-ball-v2.pt')
VERIFIER=WEIGHTS.with_name('camera-ball-v3.pt')
HUD_TEMPLATE=MODEL.with_name('camera-hud-v1.npy')
RECHECK=VERIFIER.is_file() and HUD_TEMPLATE.is_file()


def fingerprint():
    if not RECHECK:return digest(MODEL)
    files=[MODEL,VERIFIER,HUD_TEMPLATE,MODEL.parent.parent/'ball_hud.py',MODEL.parent.parent/'camera_ball.py',MODEL.parent.parent/'ball_path.py']
    return hashlib.sha256(''.join(map(digest,files)).encode()).hexdigest()


def bodies(boxes,labs,kit,width,height):
    if len(boxes)!=len(labs):raise ValueError('Body appearance mismatch')
    visible=[]
    for b,lab in zip(boxes,labs):
        team,confidence=kit.predict(lab)
        if team in ('HOME','AWAY') and confidence>=.62:
            visible.append([round(b.foot_px[0]*WIDTH/width),round(b.foot_px[1]*HEIGHT/height),
                            round((b.y2-b.y1)*HEIGHT/height),team])
    return visible


class CameraStream:
    def __init__(self,device):
        self.device=device
        self.error=None
        self.rows=[]
        self.icons=[]
        self.model=None
        self.verifier=None
        self.weights=None
        self.limit=8
        self.body_marks=[]

    def observe_bodies(self,image,boxes):
        """Use the frame already in memory for player detection or kit extraction."""
        from .overhead import marker
        row=[]
        if boxes:
            height,width=image.shape[:2]
            if (width,height)!=(WIDTH,HEIGHT):
                image=cv2.resize(image,(WIDTH,HEIGHT),interpolation=cv2.INTER_AREA)
            for b in boxes:
                x=round(b.foot_px[0]*WIDTH/width)
                y=round(b.foot_px[1]*HEIGHT/height)
                h=round((b.y2-b.y1)*HEIGHT/height)
                mark=marker(image,x,y,h)
                if mark and mark[0]>=4:row.append([x,y,h,*mark])
        self.body_marks.append(row)

    def append(self,batch,mask):
        if self.error:return
        try:
            if len(batch)!=sum(mask):raise ValueError('Packed live frame mismatch')
            if batch and self.model is None:
                self.weights=fingerprint()
                self.model=load(self.device,MODEL)
                if RECHECK:self.verifier=load(self.device,VERIFIER)
            images=[cv2.resize(f,(WIDTH,HEIGHT),interpolation=cv2.INTER_AREA) for f in batch]
            gathered=[]
            i=0
            while i<len(images):
                try:
                    part=images[i:i+self.limit]
                    values=candidates(self.model,part,self.verifier,RECHECK,paired=RECHECK)
                    if len(values)!=len(part):raise ValueError('Missing predictions')
                    gathered.extend(values)
                    i+=len(part)
                except torch.cuda.OutOfMemoryError:
                    if len(part)<2:raise
                    self.limit=max(1,len(part)//2)
            prepared=iter(zip(images,gathered,strict=True))
            for ok in mask:
                if ok:
                    image,peaks=next(prepared)
                    self.icons.append(controller_icons(image))
                    self.rows.append(peaks)
                else:
                    self.icons.append([])
                    self.rows.append([])
        except (RuntimeError,ValueError,OSError,cv2.error) as error:
            self.model=None
            self.verifier=None
            self.rows.clear()
            self.icons.clear()
            self.error=type(error).__name__

    def finish(self,folder,match_id,ingest,boxes,labs,kit,fps,offset,period_starts=(),frames=None,save_feet=False,radar=None):
        if self.error:return dict(status='reader error',error=self.error)
        players=[bodies(p,c,kit,ingest.width,ingest.height) for p,c in zip(boxes,labs,strict=True)]
        cuts=set(ingest.cut_frames)|set(period_starts)
        result=analyze(self.rows,players,self.icons,fps,ingest.live_frame_mask,cuts,offset,radar=radar)
        cues={}
        if frames is not None:
            from .possession_cues import collect
            cues=collect(result,players,frames)
        if save_feet:result['feet']=players
        else:
            from .ball_timeline import compact_motion
            result['relative_motion']=compact_motion(result,players)
        if self.body_marks:
            result['body_marks']=[]
            for i,(row,visible) in enumerate(zip(self.body_marks,players,strict=True)):
                for x,y,h,k,q,u,v in row:
                    teams=[side for a,b,c,side in visible if (a,b,c)==(x,y,h)]
                    if len(teams)==1:
                        result['body_marks'].append([i,teams[0],k,q,x,y,h,u,v])
        result.update(match_id=match_id,model=self.weights)
        out=folder/'camera-control.json'
        tmp=out.with_suffix('.partial')
        tmp.write_text(json.dumps(result,allow_nan=False,separators=(',',':')),encoding='utf8')
        tmp.replace(out)
        return dict(status='review only',observations=result['observations'],
                    contact_samples=result['contact_samples'],changes=len(result['changes']),
                    stationary_samples=result['stationary_samples'],model=self.weights,cues=cues,
                    flight_samples=len(result.get('flight_checks',[])))
