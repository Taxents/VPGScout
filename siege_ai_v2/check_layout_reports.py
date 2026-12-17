"""Compare switched and forced readers, retaining the source clock and annotation blind spots."""
from .check_disc_centres import source,measure
from .check_nexo_holdout import load
from .baseline import LAB,save
from .solo_radar import build
from .lineup_report import write_view
from .classic_radar import LABELS
import json,numpy as np

MINDSET=[
 (5480,0,0,[(50,202),(309,192),(343,276)],
 [(390,87),(490,76),(357,122),(440,118),(413,140),(333,195),(422,192),(504,187),(617,184),(360,297),(518,297)]),
 (5483,0,384,[(54,579),(255,606),(283,628),(392,610),(422,566),(299,504),(366,508),(322,577),(253,565)],
 [(323,483),(411,483),(283,525),(364,521),(268,568),(326,560),(341,551),(435,564),(564,580),(307,655),(422,650)]),
 (5484.5,672,384,[(752,587),(964,532),(988,540),(1022,543),(949,581),(943,621),(987,648),(1041,599)],
 [(982,520),(1083,523),(969,554),(1041,561),(1074,579),(961,597),(983,580),(1005,590),(1069,626),(1002,647),(1249,586)])]


def report(info,solo,cuts,layout,name):
    assert info['coverage']['clock_complete'] and info['coverage']['last_score']=='-'.join(map(str,info['expected']))
    samples=dict(solo,standalone=True,cuts=cuts,start=info['start'],fps=6,match_id=info['mid'],layout=layout)
    data=dict(match_id=info['mid'],clubs=info['teams'],vod=info['vod'],players=[],tracking=None,
              lobby=None,labels=LABELS,summary=dict(lobby_slots=0,radar_slots=0),solo=samples)
    write_view(data,LAB/(name+'.html'))


def run():
    rows,live,cuts,start=source()
    info=json.loads((LAB/'disc-holdout.json').read_bytes())
    raw=np.load(LAB/('layout-stream-'+info['vod']+'.npz'))
    assert raw['layout']=='discs' and raw['start']==start
    selected=np.split(raw['points'],raw['offsets'][1:-1])
    assert len(selected)==len(live)
    result={}
    for name,r in [('forced',rows['tri']),('correct',rows['synth']),('stream',selected)]:
        out=build(r,live,cuts)
        labels=measure(start,out['frames'])
        result[name]=dict(median=out['median'],complete=out['complete'],both=out['both_eight'],
                          live=out['live'],matches=sum(s['matched'] for s in labels),
                          marked=sum(s['marked'] for s in labels),samples=labels)
        print(name,{k:v for k,v in result[name].items() if k!='samples'})
    from .lineup_report import write_report,radar_only_inputs
    from .check_star_identity import page
    dest=LAB/'layout-automatic'
    dest.mkdir(exist_ok=True)
    symbols=radar_only_inputs(dict(anonymous_shapes=selected,shape_layout='discs'),
                              info['lobby'],info['coverage'],'0-2',6)
    assert symbols
    summary=write_report(dest,info['mid'],info['teams'],[],None,symbols,6,start,
                         'https://www.twitch.tv/videos/'+info['vod'],live,cuts=cuts)
    rendered=page(dest/'lineup.html')
    assert rendered['solo']['frames']==out['frames'] and rendered['solo']['standalone']
    assert not rendered['players'] and not rendered.get('control') and not rendered['tracking']
    write_view(rendered,LAB/'villarreal-review.html')
    r,x,l,c,t=load(1654168)
    info=json.loads((LAB/'holdout-1654168.json').read_bytes())
    for name,extra in [('baseline',None),('extension',x)]:
        out=build(r,l,c,extra=extra)
        labels=measure(t,out['frames'],MINDSET)
        result[name]=dict(median=out['median'],complete=out['complete'],both=out['both_eight'],
                          live=out['live'],matches=sum(s['matched'] for s in labels),
                          marked=sum(s['marked'] for s in labels),samples=labels)
        print(name,{k:v for k,v in result[name].items() if k!='samples'})
    report(info,out,c,'triangles','mindset-review')
    save(LAB/'layout-reports.json',result)


if __name__=='__main__':run()
