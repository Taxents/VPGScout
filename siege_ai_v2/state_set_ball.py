"""Bound stationary restart estimates with evidence on both sides of a HUD fade."""
from .replay_motion import distance, between


def support(fs,t):
    f = fs[t]
    a,b = f['fade']['span']
    if 'setup' in f['fade']:
        from .state_start import coherent
        if not coherent(fs,a,b,f['fade']['setup']):
            return
        if any(fs[i]['ball'][2]==7 for i in range(a-4,a)):
            return
        if distance(fs[b]['ball'],[111,64])<=1:
            return [a-1,b],[111,64]
        return
    proof = fs[a]['fade'].get('proof',{})
    kick = proof.get('kick')
    if proof.get('transition')!='corner' or not kick or t>=a+kick-1:
        return
    peaks = proof['peaks']
    if any(p and distance(p,peaks[0])>1.5 for p in peaks[:kick-1]):
        return
    ids = [a+j for j,p in enumerate(peaks[:kick-1]) if p and fs[a+j]['ball'][2]==1]
    if len(ids)<12 or any(distance(fs[u]['ball'],peaks[0])>1.5 or
                          fs[u]['ball'][2]!=1 or peaks[u-a][2]<210 for u in ids):
        return
    left,right = [u for u in ids if u<t],[u for u in ids if u>t]
    if len(left)<2 or len(right)<4 or right[0]-left[-1]>10:
        return
    l,r = left[-1],right[0]
    if distance(fs[l]['ball'],fs[r]['ball'])>1 or any(fs[i]['cut'] for i in range(l+1,r+1)):
        return
    return [l,r],between(fs[l]['ball'][:2],fs[r]['ball'][:2],(t-l)/(r-l))


def recover(fs,stats):
    for i,f in enumerate(fs):
        if not f.get('fade') or f['ball'][2]!=7 or f.get('flight3d') or f.get('stop'):
            continue
        result = support(fs,i)
        if not result:
            continue
        anchors,xy = result
        f.setdefault('reconstruction',{})['22'] = dict(method='set_ball',
            anchors=[[u,22] for u in anchors],previous=f['ball'][:])
        f['supports']['ball'] = anchors
        f['ball'] = [*xy,6]
        stats['stationary_restart'] += 1
