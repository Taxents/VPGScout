"""Optional same-frame shadow measurement. No route to lineup or player credit."""
from .registered_radar import RegisteredScanner
from .hud_recovery import recover_layout
from .anonymous_projection import infer,learn


def calibration_stop(count,periods):
    return min([count//2,3000]+[int(i) for i in periods if 0<i<count])


class Comparison:
    def __init__(self,weights):
        import torch
        from .temporal_radar import TemporalRadar
        from .check_temporal import measure
        from .baseline import digest
        model=TemporalRadar()
        model.load_state_dict(torch.load(weights,map_location='cpu',weights_only=True))
        model.to('cuda',memory_format=torch.channels_last).eval()
        self.weights=digest(weights)
        self.measure=lambda images,**kwargs:measure(model,images,**kwargs)
        self.scan=None
        self.result=None

    def prepare(self,store,live):
        from .perspective_radar import PerspectiveScanner,probe
        self.slanted=probe(store,live)
        self.scan=(PerspectiveScanner if self.slanted else RegisteredScanner)(self.measure)

    def append(self,frame,cut=False):
        self.scan.append(frame,cut=cut)

    def finish(self,boxes,labs,kit,live,cuts,fps,match_id,start,url,periods=()):
        if fps!=6:raise ValueError('Camera comparison requires six samples per second')
        rows,states,_=self.scan.finish()
        self.scan=None
        self.measure=None
        if not len(rows)==len(live)==len(boxes)==len(labs):raise ValueError('Missing camera samples')
        feet=[]
        for people,features in zip(boxes,labs,strict=True):
            group=[]
            for person,lab in zip(people,features,strict=True):
                side,confidence=kit.predict(lab)
                x,y=person.foot_px
                group.append([x,y,person.y2-person.y1,person.conf,
                              {'HOME':0,'AWAY':1}.get(side,-1),float(confidence)])
            feet.append(group)
        fixed=recover_layout(rows,states,live,cuts)
        boundaries=set(cuts)|{i for i in range(1,len(fixed)) if fixed[i]!=fixed[i-1]}
        accepted=[bool(m and ok) for m,ok in zip(fixed,live,strict=True)]
        stop=calibration_stop(len(rows),periods)
        masks=None
        if self.slanted:
            from .perspective_radar import disc_support
            masks=disc_support(rows,accepted,boundaries,stop)
        model=learn(feet,rows,accepted,stop,masks)
        positions,transforms=infer(feet,rows,accepted,boundaries,model,masks)
        self.result=dict(match_id=match_id,offset=start,url=url,fps=fps,weights=self.weights,
                         slanted=self.slanted,perspective=model,positions=positions,accepted=accepted,cuts=sorted(boundaries),
                         fitted=sum(bool(t) for t in transforms),live=sum(map(bool,live)))
        self.rows=rows

