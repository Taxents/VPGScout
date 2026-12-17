"""Auditably fuse direct radar runs and independently solved lineups after flight fitting."""
from collections import Counter
import numpy as np
from . import state_consensus,state_marker_flow


def subset(f):
    return {k:f[k] for k in ('team','other','ball','cut','stop','live') if k in f}


def apply(fs,offers):
    stats=Counter()
    for kind,j,start,path,edge,hits in offers:
        side=('team','other')[j//11]
        lo,hi=min(hits),max(hits)
        if kind=='scan':lo,hi=min(lo,edge),max(hi,edge)
        for t,p in enumerate(path,start):
            f=fs[t]
            if 'fusion_prior' not in f:
                f=dict(f,fusion_prior={key:f[key] for key in ('team','other','supports')},
                       fusion_sources={})
                fs[t]=f
            old=f[side][j%11]
            if old[3]!=7:raise ValueError('Occupied slot')
            players=f[side].copy()
            valid=lo<=t<=hi
            players[j%11]=[old[0],*p,6 if valid else 7,old[4]]
            f[side]=players
            if valid:
                f['supports']={**f['supports'],side:{**f['supports'][side],str(old[0]):hits}}
            f['fusion_sources'][str(j)]=[kind,edge,hits]
            stats[kind+('_supported' if valid else '_guides')]+=1
    return stats


def proposals(fs,scans,donor):
    # Both methods see only the unmodified timeline. Never chain estimates.
    used=set()
    if scans is not None:
        for j,start,path,edge,hits in state_marker_flow.propose(fs,scans):
            used.add((j,start))
            yield 'scan',j,start,path,edge,hits
    if donor is not None:
        for j,start,path,hits,k in state_consensus.propose(fs,donor):
            # A referee can move like the unassigned teammate. An independent
            # solve of the same pixels does not corroborate a shirt identity.
            side=('team','other')[k//11]
            direct=[t for t in hits if donor[t][side][k%11][3]==1]
            if len(direct)>=3 and (j,start) not in used:yield 'lineup',j,start,path,k,hits


def recover(fs,peaks,donor=None):
    if any('fusion_prior' in f for f in fs):raise ValueError('Already fused')
    if peaks is None and donor is None:return Counter()
    if any(len(s)!=len(fs) for s in (peaks,donor) if s is not None):raise ValueError('Window mismatch')
    scans=None if peaks is None else [np.asarray(r)[:,:5] for r in peaks]
    offers=list(proposals(fs,scans,donor))
    if not offers:return Counter()
    stats=apply(fs,offers)
    for kind,j,start,path,edge,hits in offers:
        if kind=='scan':
            a,b=max(0,start-20),min(len(fs),start+len(path)+20)
            data=[r.tolist() for r in scans[a:b]]
        else:
            a,b=start,min(len(fs),start+len(path)+16)
            data=[subset(f) for f in donor[a:b]]
        fs[start].setdefault('fusion_evidence',{})[kind+str(j)]=[a,data]
    return stats


def original(f):
    if 'fusion_prior' not in f:return f
    row=f.copy()
    row.update(row.pop('fusion_prior'))
    row.pop('fusion_sources')
    row.pop('fusion_evidence',None)
    return row


def restore_and_check(frames,peaks=None,donor=None):
    if not any(any(key.startswith('fusion_') for key in f) for f in frames):return frames
    base=[original(f) for f in frames]
    assert not any(any(key.startswith('fusion_') for key in f) for f in base)
    scans=other=None
    for f in frames:
        for key,(a,data) in f.get('fusion_evidence',{}).items():
            b=a+len(data)
            assert 0<=a<b<=len(frames)
            if key.startswith('scan'):
                if peaks is not None:assert data==[r[:,:5].tolist() for r in peaks[a:b]]
                if scans is None:scans=[np.empty((0,5),int)]*len(frames)
                scans[a:b]=[np.asarray(r).reshape(-1,5) for r in data]
            else:
                assert key.startswith('lineup')
                if donor is not None:assert data==[subset(g) for g in donor[a:b]]
                if other is None:other=[dict(live=False,cut=True)]*len(frames)
                other[a:b]=data
    replay=base.copy()
    assert recover(replay,scans,other)
    assert replay==frames
    return base
