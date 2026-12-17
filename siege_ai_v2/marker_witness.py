"""Second classifier for display-only handoffs on the coloured-disc HUD."""
from pathlib import Path
import numpy as np


class Witness:
    def __init__(self):
        self.model=None
        self.tail=[]
        self.rows=[]
        self.error=None

    def append(self,early,normal):
        if self.error:return
        self.tail.extend([early.copy(),normal.copy()])
        if len(self.tail)>=98:self.flush()

    def flush(self,final=False):
        if self.error or not self.tail:return
        try:
            import torch
            from .temporal_radar import TemporalRadar
            from .radar_observations import extract
            if self.model is None:
                if torch.cuda.mem_get_info()[0]<768*1024**2:raise RuntimeError('Low GPU memory')
                path=Path(__file__).with_name('models')/'disc-witness-v1.pt'
                model=TemporalRadar()
                model.load_state_dict(torch.load(path,weights_only=True,map_location='cpu'))
                self.model=model.to('cuda',memory_format=torch.channels_last).eval()
            if final:self.tail.append(self.tail[-1])
            with torch.inference_mode():
                for j in range(0,len(self.tail)-2,48):
                    block=self.tail[j:j+49]
                    if len(block)%2==0:block=block[:-1]
                    x=torch.from_numpy(np.stack(block)).cuda().float().permute(0,3,1,2)
                    u=torch.cat((x[:-2:2],x[1:-1:2],x[2::2]),1)
                    sh,col=self.model(((u-90)/64).contiguous(memory_format=torch.channels_last))
                    sh=sh.softmax(1)
                    scores=torch.cat((sh[:,:4],sh[:,4:]*col.softmax(1)),1)
                    rows=extract(scores,block[1:-1:2])
                    self.rows.extend(r[r[:,2]>=145,:8] for r in rows)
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
        if len(self.rows)==n:return self.rows


def support(span,layer,rows):
    """Require the same unambiguous colour throughout the proposed interval."""
    from math import dist
    k,seg=span['key']
    a,b=span['left'],span['right']
    if not 3<=b-a<=36 or a<0 or b>=len(rows):return
    seen=[]
    for i in range(a+1,b):
        marks=[p for p in layer['fills'].get(i,{}).get('team',[]) if p[0]==k and p[3]==seg]
        if len(marks)!=1:return
        xy=marks[0][1:3]
        readings=rows[i].tolist()
        close=[p for p in readings if dist(p[:2],xy)<=2]
        if any(p[6]!=k and p[7]>=190 for p in close):return
        if any(p[6]==k and p[7]>=205 and dist(p[:2],xy)>3.5 for p in readings):return
        if len(close)==1 and close[0][6]==k and close[0][7]>=160:seen.append(i)
    if len(seen)<max(3,.55*(b-a-1)):return
    if max(v-u for u,v in zip([a]+seen,seen+[b]))>4:return
    return seen


def timing(tr,rows):
    """Count matching strong symbols at the expected time and at two false offsets."""
    result=np.zeros((len(rows),3),np.int32)
    for i,fr in enumerate(tr['frames']):
        if i<9 or i+9>=len(rows):continue
        anchors={k:(x,y) for k,x,y,seg,q in fr['team'] if q>=.6}
        for col,j in enumerate((i,i-9,i+9)):
            keys={k for x,y,a,b,c,d,k,q in rows[j].tolist() if q>=165 and k in anchors
                  and (x-anchors[k][0])**2+(y-anchors[k][1])**2<=4}
            result[i,col]=len(keys)
    return np.vstack([np.zeros((1,3),np.int32),result.cumsum(axis=0)])


def aligned(scores,a,b):
    # Include the observed flanks because a fade can erase an entire team.
    good,early,late=scores[min(len(scores)-1,b+7)]-scores[max(0,a-6)]
    return good>=12 and good>=2*max(early,late)


def annotate(tr,layer,rows,scores=None):
    if len(rows)!=len(tr['frames']) or tr['fps']!=6 or layer.get('analysis_eligible') is not False:
        raise ValueError('Different witness timeline')
    if scores is None:scores=timing(tr,rows)
    hits=0
    for span in layer['spans']:
        if span.get('method')!='paired radar' or span.get('camera_match'):continue
        if span['end_segment']==span['key'][1]:continue
        if not aligned(scores,span['left'],span['right']):continue
        votes=support(span,layer,rows)
        if votes:
            span['marker_witness']=votes
            hits+=1
    return hits


def refine(tr,layer,primary,rows,live,blocked):
    """Retry remaining gaps at 12 Hz. Two classifiers at one tick still count once."""
    from .trajectory import proposals,merge
    if len(primary)!=2*len(rows) or len(rows)!=len(tr['frames']) or tr['fps']!=6:
        raise ValueError('Different witness cadence')
    if layer.get('analysis_eligible') is not False:raise ValueError('Playback only')
    if any(v.ndim!=2 or v.shape[1]!=8 for v in rows):raise ValueError('Unexpected witness fields')
    mixed=list(primary)
    for i,extra in enumerate(rows):
        if len(extra):
            mixed[2*i+1]=np.concatenate((primary[2*i+1],np.pad(extra,((0,0),(0,5)))))
    # Preserve the original conflict list. Reject either reader's disputed endpoints.
    shadow=dict(layer)
    offers=proposals(tr,mixed,dict(live=live),shadow,blocked)
    conflicts={(int(i),p['symbol']) for i,g in layer.get('marker_conflicts',{}).items() for p in g}
    scores=timing(tr,rows)
    safe=[p for p in offers if aligned(scores,p['left'],p['right']) and all((t,p['symbol']) not in conflicts for t in (p['left'],p['right']))]
    layer['second_reader_windows']=len(merge(tr,layer,safe))
    layer['witness_links']=annotate(tr,layer,rows,scores)

