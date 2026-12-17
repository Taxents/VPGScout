"""Independently recompute the displayed movement examples from the exported evidence."""
import json,sys,math
from statistics import median
from collections import Counter
from .baseline import LAB,save
from .replay_motion import distance


def check(worker):
    source=next((LAB/'solo-integrated').glob('auto_*/lineup.html')) if worker else LAB/'solo-review/lineup.html'
    prefix='weak' if '--weak' in sys.argv else 'solo'
    if prefix=='weak':source=LAB/'weak-review.html'
    if '--fade' in sys.argv:
        source=LAB/'fade-review/lineup.html'
        prefix='fade'
    d=json.JSONDecoder().raw_decode(source.read_text(encoding='utf8').split('const data=')[1])[0]
    s=d['solo']
    rows=json.loads((LAB/(prefix+'-runs.json')).read_bytes())
    totals=Counter()
    for r in rows:
        a,b,k,side=[r[x] for x in ('first','last','key','side')]
        assert b-a==12 and not set(d['ball_timeline']['camera']['cuts']).intersection(range(a+1,b+1))
        obs=[{p[2]:p for p in f[side] if p[3]>=180} for f in s['frames'][a:b+1]]
        ball=s['ball'][a:b+1]
        assert all(ball) and max(distance(x,y) for x,y in zip(ball,ball[1:]))<=7.5
        moves={}
        for key in set.intersection(*(set(g) for g in obs)):
            path=[g[key] for g in obs]
            lengths=[distance(x,y) for x,y in zip(path,path[1:])]
            if max(lengths)>2.65:continue
            u,v=path[0],path[-1]
            moves[key]=((v[0]-u[0])*105/194,(v[1]-u[1])*68/106)
            if key==k:
                near=min(distance(p,q) for p,q in zip(path,ball))
                assert near>=6 and abs(near-r['near'])<1e-6
                assert distance(u,v)>=.8*sum(lengths)
        vec=moves.pop(k)
        assert len(moves)==r['peers']>=4
        size=math.hypot(*vec)
        shift=median(sum(x*y for x,y in zip(vec,p))/size for p in moves.values())
        assert size>=8 and size-shift>=5 and abs(shift-r['groupShift'])<1e-6 and abs(size-r['range'])<1e-6
        totals['disc' if side else 'triangle']+=1
    assert totals['disc'] and totals['triangle']
    print(totals)
    save(LAB/(prefix+'-examples.json'),dict(samples=len(rows)*13,totals=totals,worker=worker))


if __name__=='__main__':check('--worker' in sys.argv)
