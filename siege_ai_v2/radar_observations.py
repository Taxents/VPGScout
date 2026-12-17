"""Compact, source-ordered radar evidence for offline association."""
import numpy as np
import torch

# One byte per field. Circle probability is the total softmax mass of all
# player colours, not the strength of the highest scoring individual colour.
FIELDS=('x','y','circle','opponent','ball','ring','colour','score','alt','alt_score','db','dg','dr')
LIMIT=56


def extract(scores,images,*,bounds=(13,210,11,116)):
    if max(scores.shape[-2:])>256:raise ValueError('Radar coordinates exceed byte range')
    circles=scores[:,4:].sum(dim=1)
    strength=torch.maximum(circles,scores[:,1:4].amax(dim=1))
    maxima=torch.nn.functional.max_pool2d(strength,5,1,2)
    masked=torch.where((strength==maxima)&(strength>=.20),strength,0.)
    values,index=masked.flatten(1).topk(LIMIT,dim=1)
    y=index//scores.size(3)
    x=index%scores.size(3)
    batch=torch.arange(len(images),device=scores.device)[:,None]
    selected=scores.permute(0,2,3,1)[batch,y,x]
    prob,cls=selected[:,:,4:].topk(2,dim=2)
    def byte(t):return (t*255).round()
    raw=torch.stack((x,y,byte(circles[batch,y,x]),byte(selected[:,:,1]),byte(selected[:,:,2]),
        byte(selected[:,:,3]),cls[:,:,0]+4,byte(prob[:,:,0]),cls[:,:,1]+4,byte(prob[:,:,1])),2)
    raw[values==0]=0
    packed=raw.byte().cpu().numpy()
    result=[]
    for im,row in zip(images,packed,strict=True):
        left,right,top,bottom=bounds
        if not (5<=left<=right<im.shape[1]-5 and 5<=top<=bottom<im.shape[0]-5):
            raise ValueError('Unsafe radar bounds')
        row=row[(row[:,0]>=left)&(row[:,0]<=right)&(row[:,1]>=top)&(row[:,1]<=bottom)]
        u,v=row[:,0].astype(int),row[:,1].astype(int)
        # Compare the centre to a surrounding annulus. Retain no image pixels.
        centre=sum(im[v+dy,u+dx].astype(np.int32) for dx,dy in ((0,0),(1,0),(-1,0),(0,1),(0,-1)))
        bg=sum(im[v+dy,u+dx].astype(np.int32) for dx,dy in ((0,-5),(0,5),(-5,0),(5,0),(-4,-4),(4,4),(4,-4),(-4,4)))
        delta=np.clip(128+centre//5-bg//8,0,255).astype(np.uint8)
        result.append(np.concatenate([row,delta],axis=1))
    return result


class Capture:
    """One early crop and one normal crop per camera sample. Release batches immediately."""
    def __init__(self,device):
        self.device=device
        self.model=None
        self.batch=[]
        self.rows=[]
        self.colour_batches=[]
        self.error=None

    def append(self,early,normal):
        if self.error:return
        self.batch.extend((early.copy(),normal.copy()))
        if len(self.batch)>=24:self.flush()

    def flush(self):
        if not self.batch:return
        from .classic_radar import load,detect
        try:
            if self.model is None:self.model=load(self.device)
            detect(self.model,self.batch,observations=self.rows,colour_batches=self.colour_batches)
        except (RuntimeError,ValueError,OSError) as exc:
            self.error=type(exc).__name__
            self.rows.clear()
            self.model=None
        finally:
            self.batch.clear()

    def finish(self):
        self.flush()
        self.model=None
        return self.rows


def save(path,rows,*,mid,vod,start,fps,live,cuts,model,track_key):
    import json
    if len(rows)!=2*len(live) or any(row.shape[1:]!=(len(FIELDS),) or row.dtype!=np.uint8 for row in rows):
        raise ValueError('Observation timeline mismatch')
    meta=dict(schema=1,match=mid,vod=vod,start=start,camera_fps=fps,radar_fps=fps*2,
              fields=FIELDS,weights=model,track_key=track_key,roi=[528,566,224,128],canvas=[1280,720],
              timebase='resampled intervals, early then regular',analysis_eligible=False)
    offsets=np.cumsum([0]+[len(r) for r in rows],dtype=np.int32)
    temp=path.with_suffix('.partial')
    with temp.open('wb') as out:
        np.savez_compressed(out,metadata=json.dumps(meta),offsets=offsets,points=np.concatenate(rows),
                            live=np.asarray(live,dtype=bool),cuts=np.asarray(sorted(cuts),dtype=np.int32))
    temp.replace(path)
    return meta

def read(path,data,detail):
    import json
    tr=data['tracking']
    with np.load(path,allow_pickle=False) as src:
        meta=json.loads(str(src['metadata']))
        points,offsets=src['points'],src['offsets']
        if (meta['schema']!=1 or meta['analysis_eligible'] is not False or
                meta['fields']!=list(FIELDS) or meta['track_key']!=data['track_key'] or
                meta['weights']!=data['model'] or meta['match']!=data['match_id'] or
                meta['vod']!=data['vod'] or meta['start']!=tr['start'] or
                meta['camera_fps']!=tr['fps'] or meta['radar_fps']!=2*tr['fps'] or
                meta['roi']!=[528,566,224,128] or meta['canvas']!=[1280,720] or
                not np.array_equal(src['live'],detail['live']) or
                not np.array_equal(src['cuts'],sorted(detail['cuts']))):
            raise ValueError('Different source or calibration')
        if (points.dtype!=np.uint8 or points.shape[1:]!=(len(FIELDS),) or offsets.dtype!=np.int32 or
                offsets.shape!=(2*len(tr['frames'])+1,) or offsets[0]!=0 or offsets[-1]!=len(points)
                or np.any(np.diff(offsets)<0) or np.any(np.diff(offsets)>LIMIT)):
            raise ValueError('Invalid peak index')
    return [points[a:b] for a,b in zip(offsets,offsets[1:])]

