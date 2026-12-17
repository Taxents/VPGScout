from siege_ai_v2.check_disc_centres import source,build
from siege_ai_v2.check_nexo_holdout import load
from siege_ai_v2.check_solo_paths import fixture
from collections import Counter,defaultdict
from siege_ai_v2.baseline import LAB,save
results=[]
d,l,c,t=source()
a,_,b,z,u=load(1654168)
for r,live,cuts,start in [(d['synth'],l,c,t),(a,b,z,u),(*fixture(False),1480)]:
 frames=build(r,live,cuts)['frames']
 cr=[]
 build(r,live,cuts,crowded=cr)
 tracks=defaultdict(dict)
 for i,(group,opp) in enumerate(frames):
  labels={(x,y):k for x,y,q,_,_,_,k,s,*_ in r[i].tolist() if s>=190}
  for x,y,k,q in group:tracks[k][i]=(x,y,labels.get((x,y)) if q else None)
 from itertools import combinations
 seen={}
 cases=[]
 for i,(g,_) in enumerate(frames):
  for p,q in combinations(g,2):
   x,y,k,v=p;u,w,h,f=q
   if not v or not f or (x-u)**2+(y-w)**2>25 or i-seen.get(tuple(sorted([k,h])),-10)<8:continue
   seen[tuple(sorted([k,h]))]=i
   def vote(z,t):
    counts=Counter(tracks[z][s][2] for s in range(t,t+4) if s in tracks[z] and tracks[z][s][2])
    if counts and counts.most_common(1)[0][1]>=2:return counts.most_common(1)[0][0]
   a,b=vote(k,i-5),vote(h,i-5);r1,s1=vote(k,i+2),vote(h,i+2)
   if a and b and a!=b:cases.append((i,k,h,a,b,r1,s1,(x,y),(u,w)))
 summary=Counter('unresolved' if not x[5] or not x[6] else 'same' if x[3:5]==x[5:7] else 'swap' if x[3:5]==x[5:7][::-1] else 'other' for x in cases)
 results.append(dict(start=start,summary=dict(summary),cases=cases,trial_joins=len(cr),added=sum(len(p) for _,_,p,_ in cr)))
 print(start,summary,len(cr))
save(LAB/'crowded-paths.json',results)
