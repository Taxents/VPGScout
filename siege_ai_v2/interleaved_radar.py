"""Two additional HUD samples per camera interval in the unused strip."""
from pathlib import Path
import numpy as np


GRAPH=('[0:v:0]split=3[main][aux][temporal];[main]fps=6,scale=1280:720,format=bgr24[cam];'
       '[aux]fps=6:round=up,scale=1280:720,format=bgr24,crop=224:128:528:566[early];'
       '[temporal]fps=12,scale=1280:720,format=bgr24,crop=224:128:528:566,'
       'tile=2x1:nb_frames=2,setpts=PTS-STARTPTS[two];'
       '[early][two]hstack=shortest=1,pad=1280:128:0:0[strip];'
       '[cam][strip]vstack=shortest=1[packed]')


class Interleaved:
    def __init__(self):
        self.model=None
        self.tail=[]
        self.rows=[]
        self.error=None

    def append(self,early,late):
        if self.error:return
        if not self.tail:self.tail.append(early.copy())
        self.tail.extend((early.copy(),late.copy()))
        if len(self.tail)>=99:self.flush()

    def flush(self,final=False):
        if self.error or not self.tail:return
        try:
            import torch
            from .temporal_radar import TemporalRadar
            from .pair_shapes import infer
            if self.model is None:
                if torch.cuda.mem_get_info()[0]<768*1024**2:raise RuntimeError('Low GPU memory')
                path=Path(__file__).with_name('models')/'disc-witness-v1.pt'
                model=TemporalRadar()
                model.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
                self.model=model.to('cuda',memory_format=torch.channels_last).eval()
            if final:self.tail.append(self.tail[-1])
            rows=infer(self.model,self.tail,lambda:None)[1:-1]
            if len(rows)!=len(self.tail)-2:raise ValueError('Different temporal timeline')
            self.rows.extend(rows)
            del self.tail[:-2]
        except InterruptedError:raise
        except (ValueError,OSError,RuntimeError) as exc:
            self.error=type(exc).__name__
            self.model=None
            self.rows.clear()
            self.tail.clear()

    def finish(self,n):
        self.flush(True)
        self.model=None
        self.tail.clear()
        if len(self.rows)==2*n:return self.rows


def refine(tr,layer,primary,temporal,live,blocked,*,camera_marks=None):
    """Retry unresolved paths once, preserving the existing camera and radar decisions."""
    from .trajectory import proposals,merge
    from .replay_repair import repair
    from .marker_witness import timing,aligned,annotate
    n=len(tr['frames'])
    if (len(temporal)!=2*n or len(primary)!=2*n or len(live)!=n or tr['fps']!=6
            or layer.get('analysis_eligible') is not False or 'replacements' in layer):
        raise ValueError('Different interleaved timeline')
    if any(v.ndim!=2 or v.shape[1]!=13 for v in temporal):raise ValueError('Unexpected temporal fields')
    regular=[r[:,:8] for r in temporal[1::2]]
    scores=timing(tr,regular)
    joined=[r for pair in zip(primary,temporal) for r in pair]
    shadow=dict(layer)
    offers=proposals(tr,joined,dict(live=live),shadow,blocked)
    conflicts={(int(i),p['symbol']) for i,g in layer.get('marker_conflicts',{}).items() for p in g}
    safe=[p for p in offers if aligned(scores,p['left'],p['right']) and
          all((t,p['symbol']) not in conflicts for t in (p['left'],p['right']))]
    layer['second_reader_windows']=len(merge(tr,layer,safe))
    detail=dict(live=live,cuts=layer['boundaries'],fps=6,offset=tr['start'])
    repair(tr,detail,joined,layer,blocked,allow=lambda a,b:aligned(scores,a,b))
    layer['witness_links']=annotate(tr,layer,regular,scores)
    if camera_marks:
        from .joint_paths import extend
        extend(tr,layer,camera_marks,temporal,live,blocked,scores=scores)
        from .colour_confusion import camera_votes
        adjusted,projected,votes=camera_votes(tr,camera_marks,temporal)
        if votes:
            kept=extend(tr,layer,projected,adjusted,live,blocked,scores=scores,confusion=True)
            for span in layer['spans'][len(layer['spans'])-len(kept):]:
                span['colour_checks']=[r for r in votes if r[1]==span['key'][0] and r[0] in span['marked']]
    from .disc_paths import recover
    recover(tr,layer,primary,temporal,live,blocked,camera_marks or {})
    from .sparse_motion import recover as sparse
    sparse(tr,layer,primary,temporal,live,blocked,camera_marks or {})
    from .short_motion import recover as short_motion
    short_motion(tr,layer,live,blocked,camera_marks or {},temporal)
    from .replay_gaps import audit
    layer['unresolved']=audit(tr,layer,live,blocked,temporal)

