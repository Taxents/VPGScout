"""Quantify the effect of secondary peak detection on existing extensions."""
from .score_seven import read,sections,supported,load,np,cdist,save,LAB
from .check_solo_paths import fixture
from .solo_radar import build
from .fade_extension import extend
from collections import Counter
from copy import deepcopy


def run():
    data={}
    evidence={}
    for i,_,other,s in sections():
        if i<3000 or not supported(s):continue
        for j in range(9,len(other)-9):
            def points(k):
                row=other[k]
                return row[row[:,3]>=200,:2].astype(float)+[0,3]
            evidence[i+j]=points(j),points(j+9)
    for name in ('noir','mindset'):
        if name=='noir':
            raw,live,cuts=fixture(False)
            aux=read('fade-stream')
        else:
            raw,aux,live,cuts,_=load(1654168)
        seven=read('seven-'+name)
        base=build(raw,live,cuts)['frames']
        for method,readers in [('fade',[aux]),('new',[seven]),('both',[aux,seven])]:
            f=deepcopy(base)
            for extra in readers:
                extend(raw,extra,f,set(cuts)|{i for i,v in enumerate(live) if not v})
            stats=Counter()
            for i,(a,b) in enumerate(f):
                added=a[len(base[i][0]):]
                stats['added']+=len(added)
                stats['both8']+=int(min(len(a),len(b))>=8)
                stats['full']+=int(len(a)+len(b)==22)
                if name=='noir' and added and i in evidence:
                    pts=np.array([p[:2] for p in added])
                    stats['tested']+=len(pts)
                    for key,v in zip(('agreed','delayed'),evidence[i]):
                        stats[key]+=int((cdist(pts,v)<=2).any(1).sum())
            print(name,method,stats,flush=True)
            data[name+'-'+method]=stats
    save(LAB/'seven-paths.json',data)


if __name__=='__main__':run()
