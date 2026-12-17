"""Test opposing-view shape consistency and time-displaced negative controls."""
import json,numpy as np
from .baseline import LAB,digest,save
from .pair_shapes import agreement


def load(info,w,index):
    source=np.load(LAB/f"shape-{w['start']}-{index}.npz")
    key='start' if not index else 'alternate'
    model=['radar-fade','radar-motion-1','radar-colour-discs','radar-transfer'][index]
    assert source['model']==digest(LAB/(model+'.pt'))
    assert source['vod']==info['views'][int(bool(index))]['vod']
    assert abs(source['start']-w[key])<=.001 and source['hz']==6
    rows=np.split(source['points'],source['offsets'][1:-1])
    assert len(rows)==len(w['matches'])
    return rows


def review(index):
    info=json.loads((LAB/'pair-review.json').read_text())
    output=[]
    for w in info['windows']:
        a,b=[load(info,w,k) for k in (0,index)]
        result=agreement(a,b,w['shift'])
        n=[sum(map(len,row)) for row in result['rows']]
        record=dict(start=w['start'],controls=result['controls'],median=float(np.median(n)),
                    complete=n.count(22),at_least_16=sum(v>=16 for v in n),empty=n.count(0))
        print(record,flush=True)
        output.append(record)
    save(LAB/f'shape-evidence-{index}.json',output)


if __name__=='__main__':
    import sys
    review(int(sys.argv[1]))
