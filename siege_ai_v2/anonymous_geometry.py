"""Anonymous HUD positions when colour uniqueness fails. Never infer player IDs."""
from collections import Counter
import numpy as np
from .baseline import LAB,digest,save
from .lineup_tracking import opponent_tracks


def geometry(rows,live,cuts,fps=6):
    if len(rows)!=len(live):raise ValueError('Different live mask')
    def team(index):
        markers=[]
        for row in rows:
            # The shape head distinguishes own markers from opposition markers.
            # Colour can repeat when the stream fades or the palette shifts.
            positions=[[x,y,1,p[index]/255] for x,y,*p in row.tolist() if p[index]>=215]
            markers.append(positions if len(positions)<=11 else [])
        return opponent_tracks(markers,fps,live,cuts)
    return team(0),team(1)


def audit():
    import json
    from .check_disc import DISCS,score
    d=json.loads((LAB/'anonymous-1656073'/'camera-control.json').read_text())
    with np.load(LAB/'anonymous-disc-motion.npz',allow_pickle=False) as z:
        if (str(z['model'])!=digest(LAB/'radar-motion-triangles.pt') or str(z['vod'])!='2955082351'
            or int(z['start'])!=d['offset'] or int(z['hz'])!=d['fps'] or d['match_id']!=1656073):
            raise ValueError('Different source')
        points=z['points']
        off=z['offsets']
    rows=[points[a:b] for a,b in zip(off,off[1:])]
    triangles,discs=geometry(rows,d['live'],d['cuts'])
    check=Counter()
    for sec,targets in DISCS.items():check.update(score(targets,discs[(sec-42)*6]))
    report=dict(live=sum(d['live']),triangles=sum(map(len,triangles)),discs=sum(map(len,discs)),
        both_eight=sum(min(len(a),len(b))>=8 for a,b in zip(triangles,discs)),
        both_full=sum(len(a)==len(b)==11 for a,b in zip(triangles,discs)),disc_check=check,
        triangle_fragments=len({p[2] for f in triangles for p in f}),
        disc_fragments=len({p[2] for f in discs for p in f}))
    assert all(len(f)<=11 for team in (triangles,discs) for f in team)
    print(report)
    save(LAB/'geometry-trial.json',dict(report=report,scope='Anonymous screen geometry, no identity, match or action credit'))
    return triangles,discs


if __name__=='__main__':audit()
