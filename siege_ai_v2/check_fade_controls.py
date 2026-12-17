"""Count spurious extensions under temporal shifts and a non-radar crop."""
from .check_transparency import fixture,build,load,OUTPUT,LAB,save


def check():
    r,l,c=fixture(False)
    extra=load('transparent-full.npz',OUTPUT,528)
    base=build(r,l,c)
    blank=load('transparent-empty-new.npz',OUTPUT,276)
    def count(rows):
        out=build(r,l,c,extra=rows)
        a,b=base['frames'],out['frames']
        return dict(total=out['stats'][0]['extended'],
                    clip=sum(len(b[t][0])-len(a[t][0]) for t in range(3216,3756)))
    results={'aligned':count(extra),'outside':count(extra[:3216]+blank+extra[3756:])}
    for lag in (-30,-6,6,30):
        shifted=extra[lag:]+extra[:lag]
        # Never use a wrapped observation at either end.
        if lag<0:shifted[:-lag]=[blank[0][:0]]*(-lag)
        else:shifted[-lag:]=[blank[0][:0]]*lag
        results[str(lag)]=count(shifted)
    print(results)
    assert results['outside']['clip']==0 and results['aligned']['clip']>0
    assert all(v['total']*4<results['aligned']['total'] for k,v in results.items() if k not in ('aligned','outside'))
    save(LAB/'fade-controls.json',results)


if __name__=='__main__':check()
