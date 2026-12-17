"""Compare visible player counts and short count dips after all default fills."""
from .score_seven import read,page,LAB,load,np,save,measure,MINDSET
from .solo_radar import build
from .lineup_report import write_view


def stats(s):
    count=np.array([[len(g) for g in fr] for fr in s['frames']])
    for p in s.get('contrast',[]):count[p['end']+1:p['start'],p['side']]+=1
    for clip in s.get('unclassified',[]):
        for j,groups in enumerate(clip['frames']):
            i=clip['first']+j
            assert not count[i].any()
            count[i]=list(map(len,groups))
    assert np.max(count)<=11
    dips=[]
    for group in count.T:
        runs=[]
        for threshold in range(1,12):
            idx=np.flatnonzero(group>=threshold)
            runs.extend(np.diff(idx)-1)
        dips.append(sum(1 for n in runs if 1<=n<=6))
    return dict(unclassified=sum(len(clip['frames']) for clip in s.get('unclassified',[])),changes=int(np.abs(np.diff(count,axis=0)).sum()),short_dips=dips,
                full=int((count.sum(1)==22).sum()),eight=int((count.min(1)>=8).sum()),
                marker_samples=int(count.sum()),extensions=s['stats'][0]['extended'])


def run():
    report={}
    for name in ('noir','mindset'):
        old=page(LAB/('contrast-'+name+'.html'))
        before=old['solo']
        if name=='mindset':
            r,_,live,cuts,t=load(1654168)
            current=build(r,live,cuts,extra=read('seven-mindset'))
            updated=dict(old,solo=dict(before,**current))
            write_view(updated,LAB/'seven-mindset.html')
        else:updated=page(LAB/'seven-review/lineup.html')
        after=updated['solo']
        for a,b in zip(before['frames'],after['frames'],strict=True):
            assert sorted((x,y,q) for x,y,k,q in a[0] if q)==sorted((x,y,q) for x,y,k,q in b[0] if q) and a[1]==b[1]
        assert before['ball']==[list(p) if p else None for p in after['ball']]
        for k,s in [('previous',before),('seven',after)]:
            summary=stats(s)
            if name=='mindset':
                labels=measure(t,s['frames'],MINDSET)
                summary['labelled']=sum(v['matched'] for v in labels)
            report[name+'-'+k]=summary
            print(name,k,summary)
    save(LAB/'seven-replay.json',report)


if __name__=='__main__':run()
