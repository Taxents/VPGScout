"""Short camera gaps constrained by full-rate pitch flow and two camera fits."""
import numpy as np
from .state_geometry import METRES


def solve(left, right, flow, ratio):
    if not (2 <= len(flow)/5 <= 10 and len(flow)%5 == 0 and .2 < ratio < .85):
        return
    a,b = np.array(left),np.array(right)
    if max(a[3],b[3]) > 1.1 or abs(a[2]-b[2]) > .003:
        return
    f = np.array(flow)
    if not np.isfinite(f).all() or f[:,2].min()<45 or f[:,3].max()>10:
        return
    scale = np.linspace(a[2],b[2],len(f)+1)
    delta = -f[:,:2]*METRES*scale[:-1,None]/[1,ratio]
    if np.linalg.norm(delta,axis=1).max() > 1.3:
        return
    residual = b[:2]-a[:2]-delta.sum(0)
    if np.linalg.norm(residual)>1.1:
        return
    poses = []
    for i in range(5,len(f),5):
        xy = a[:2]+delta[:i].sum(0)+residual*i/len(f)
        poses.append([*xy.round(5).tolist(),round(float(scale[i]),7),1.35])
    return poses


def recover(fs, rows, model, stats):
    left = None
    for i,f in enumerate(fs):
        if not f['live'] or f['cut']:
            left = None
        if not f['live'] or not f.get('camera_pose'):
            continue
        if left is not None and 2 <= i-left <= 10:
            flow = [r[0] for r in rows[5*left+3:5*i+3]]
            path = solve(fs[left]['camera_pose'],f['camera_pose'],flow,model['ratio'])
            if path:
                fs[left]['view_bridge'] = [i,model['ratio'],flow]
                for j,p in enumerate(path,left+1):
                    fs[j]['camera_pose'] = p
                    fs[j]['view_from'] = left
                    stats['camera_bridges'] += 1
        left = i


def verify(fs,i):
    a = fs[i]['view_from']
    b,ratio,flow = fs[a]['view_bridge']
    assert a<i<b and len(flow)==5*(b-a)
    assert all(f['live'] and not f['cut'] for f in fs[a+1:b+1])
    path = solve(fs[a]['camera_pose'],fs[b]['camera_pose'],flow,ratio)
    assert path and fs[i]['camera_pose']==path[i-a-1]
