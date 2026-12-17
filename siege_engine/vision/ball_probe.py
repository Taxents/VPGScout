"""Optional numerical controls for the lower overlay and ball appearance.

These controls cannot write into the production bank. The alternative model
and moving panel candidates remain diagnostics until separately reviewed.
"""
from __future__ import annotations

import hashlib
import json

import numpy as np


def moving_candidates(full,indices,cuts):
    """Choose one moving, coherent peak in the panel, rejecting static marks."""
    x,y,q=full.transpose(2,0,1)
    inside=(q>.75)&(x>350)&(x<610)&(y>410)
    if len(full)<2 or not inside.any():
        return np.empty(0,np.intp),np.zeros((0,3),np.float32)
    neighbor=np.zeros_like(q)
    immobile=np.zeros_like(inside)
    d=np.square(full[1:,:,None,:2]-full[:-1,None,:,:2]).sum(-1)
    clean=((np.diff(indices)==1)&~cuts[indices[1:]])[:,None,None]
    same=(d<=2.25**2)&clean
    immobile[1:]|=(same&(q[:-1,None,:]>=.6)).any(2)
    immobile[:-1]|=(same&(q[1:,:,None]>=.6)).any(1)
    close=(d>=3.0**2)&(d<64.**2)&clean
    weight=np.where(close,np.exp(-d/(2*40.**2)),0.)
    neighbor[1:]=(weight*q[:-1,None,:]).max(2)
    neighbor[:-1]=np.maximum(neighbor[:-1],(weight*q[1:,:,None]).max(1))
    score=np.where(inside&~immobile&(neighbor>.25),q+.3*neighbor,0)
    rows=np.flatnonzero(score.max(1)>0)
    return rows,full[rows,score[rows].argmax(1)]


class BallProbe:
    def __init__(self,*,alternate=False,panel=False):
        self.alternate=alternate
        self.panel=panel

    def begin(self,n):
        self.panel_peaks={}
        self.anchors={}
        self.other=None
        if self.panel:
            self.panel_peaks={d:np.zeros((5*n,8,3),np.float32) for d in (False,True)}
            self.anchors={d:np.zeros((n,3),np.float32) for d in (False,True)}
        if self.alternate:
            self.other=np.zeros((5*n,8,3),np.float32)
        self.undecided=[]

    def observe(self,runner,rgb,t,indices,motion_valid,present,out):
        import torch
        key=(5*indices[:,None]+np.arange(5)).ravel()
        if runner.decided:
            streams={runner.dark:out.ball[key].reshape(-1,5,8,3)}
            if self.alternate:
                valid=motion_valid if runner.dark else present
                rows=runner._exposures(rgb,t,torch.as_tensor(valid,device=runner.device),not runner.dark)
                self.other[key]=rows.cpu().numpy().reshape(-1,8,3)
        else:
            # This bounded period already measures both models. Copy the
            # primary now, before the final choice can replace the opening.
            first=out.ball[key]
            dark=runner.alternates[-1][1]
            streams={False:first.reshape(-1,5,8,3),True:dark.reshape(-1,5,8,3)}
            if self.alternate:
                self.undecided.append((key,first,dark))
        if not self.panel:
            return
        from . import ball_features,ops
        for dark,bank in streams.items():
            rows,peaks=moving_candidates(bank[:,2],indices,out.cut)
            if not len(rows):
                continue
            runner.check()
            central=t[torch.as_tensor(rows,device=runner.device)]
            samples=torch.stack((central-2,central-1,central+1,central+2),1).reshape(-1)
            anchors=torch.as_tensor(peaks[:,:2],device=runner.device).repeat_interleave(4,0)
            model=runner.model("dark" if dark else "ball")
            features,origin=ball_features.features(rgb,samples,model.dtype,not dark,runner.kernel,anchors)
            found=ops.ball_peaks(model(features),160,160,roi=origin,source=rgb.shape[1:3])
            values=found.cpu().numpy().reshape(-1,4,8,3)
            tick=indices[rows]
            phases=np.array([0,1,3,4])
            valid=(present if dark else motion_valid)[rows][:,phases]
            values[~valid]=0
            self.anchors[dark][tick]=peaks
            self.panel_peaks[dark][5*tick[:,None]+phases]=values

    def save(self,path,obs):
        dark=obs.meta["model"]=="dark"
        data={}
        if self.panel:
            data["panel"]=self.panel_peaks[dark]
            data["anchor"]=self.anchors[dark]
            data["anchor"][~obs.live]=0
        if self.alternate:
            for key,first,second in self.undecided:
                self.other[key]=first if dark else second
            data["alternate"]=self.other
        for k in ("panel","alternate"):
            if k in data:
                data[k].reshape(-1,5,8,3)[~obs.live]=0
        with path.open("rb") as f:
            sha=hashlib.file_digest(f,"sha256").hexdigest()
        proof=dict(match_id=obs.meta["match_id"],model=obs.meta["model"],source=sha,
                   timebase=obs.meta["timebase"],clock=obs.meta["clock"])
        with path.with_name(path.stem+"-ball-probe.npz").open("xb") as f:
            np.savez_compressed(f,meta=json.dumps(proof),pts=obs.pts,**data)
        return int(np.count_nonzero(data["anchor"][:,2])) if self.panel else 0
