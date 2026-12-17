"""Compare old and current anonymous playback estimates with another broadcast."""
from .score_seven import sections,supported,page,LAB,save,np,cdist,Counter


def run():
    old=page(LAB/'contrast-noir.html')['solo']['frames']
    new=page(LAB/'seven-review/lineup.html')['solo']['frames']
    stats=Counter()
    for start,_,other,s in sections():
        if start<3000 or not supported(s):continue
        for j in range(9,len(other)-9):
            def points(t,k=3):
                row=other[t]
                return row[row[:,k]>=200,:2].astype(float)+[0,3]
            i=start+j
            for name,fr in [('old',old),('new',new)]:
                estimates=np.array([p[:2] for p in fr[i][0] if not p[3]]).reshape(-1,2)
                stats[name+'_tested']+=len(estimates)
                for key,ref in [('aligned',points(j)),('late',points(j+9)),('early',points(j-9)),('opponent',points(j,2))]:
                    stats[name+'_'+key]+=int((cdist(estimates,ref)<=2).any(1).sum())
    print(stats)
    save(LAB/'seven-alignment.json',stats)


if __name__=='__main__':run()
