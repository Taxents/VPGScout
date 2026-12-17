"""Additional independent Mindset centres on 2x radar sheets. Ambiguous symbols omitted."""
from .score_seven import page,LAB,save,np,cdist
from scipy.optimize import linear_sum_assignment

REF=[
(5132,0,256,[(43,394),(160,394),(143,422),(167,428),(186,365),(214,367),(242,367),(216,395)]),
(5133,448,256,[(493,386),(577,363),(603,370),(630,370),(658,367),(581,394),(587,431)]),
(5220,0,0,[(30,126),(45,91),(58,95),(54,118),(58,147),(94,146),(115,99),(188,120)]),
(5222,0,256,[(30,381),(46,346),(58,351),(54,375),(58,402),(95,391),(115,355),(188,376)]),
(5680,0,0,[(325,43),(350,46),(358,76),(318,90),(337,85),(356,103),(361,131),(413,127)]),
(5681,448,0,[(761,60),(778,52),(790,82),(745,102),(773,99),(787,109),(791,143),(855,128)]),
(5682,0,256,[(320,322),(298,336),(332,340),(294,380),(329,382),(333,407),(257,393),(411,385)]),
(5830,0,0,[(199,93),(275,125),(380,139),(309,202),(149,211)])]


def run():
    data={}
    for name in ('contrast','seven'):
        s=page(LAB/(name+'-mindset.html'))['solo']
        assert s['start']==4967 and s['fps']==6
        results=[]
        for at,x,y,labels in REF:
            i=(at-s['start'])*6
            pts=[p[:2] for p in s['frames'][i][0]]
            for clip in s.get('unclassified',[]):
                j=i-clip['first']
                if 0<=j<len(clip['frames']):pts.extend(v[:2] for v in clip['frames'][j][0])
            for p in s['contrast']:
                if not p['side'] and p['end']<i<p['start']:pts.append(p['points'][i-p['end']-1])
            d=cdist((np.array(labels)-[x,y])/2,np.array(pts).reshape(-1,2))
            a,b=linear_sum_assignment(np.where(d<=2,d,100))
            hits=[int(j) for j,k in zip(a,b) if d[j,k]<=2]
            results.append(dict(at=at,labels=len(labels),shown=len(pts),matched=len(hits),hits=hits))
        data[name]=results
        print(name,sum(r['matched'] for r in results),sum(r['labels'] for r in results),
            [(r['at'],r['matched'],r['shown']) for r in results])
    save(LAB/'seven-centres.json',data)


if __name__=='__main__':run()
