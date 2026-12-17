"""Refresh isolated reports using their exact displayed trajectories, including fades."""
from .check_pair_crossing import source,fixture,load,resolve,LAB
from .check_star_identity import page
from .lineup_report import write_view


def run():
    d,l,c,t=source()
    a,_,b,z,u=load(1654168)
    for name,file,(r,live,cuts,start) in zip(('villarreal','mindset','noir'),
        ('villarreal-review','mindset-review','fade-review/lineup'),
        [(d['synth'],l,c,t),(a,b,z,u),(*fixture(False),1480)]):
        data=page(LAB/(file+'.html'))
        s=data['solo']
        assert s['start']==start and len(s['frames'])-len(r) in (0,1)
        if len(r)<len(s['frames']):assert s['frames'][-1]==[[],[]]
        events=resolve(r,s['frames'][:len(r)],set(cuts)|{i for i,v in enumerate(live) if not v})
        s['crossings']=events
        print(name,len(events),sum(len(l['points']) for e in events for l in e['links']))
        write_view(data,LAB/('crossing-'+name+'.html'))


if __name__=='__main__':run()
