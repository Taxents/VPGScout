"""Audit the new estimates separately from the evidence that drives ratings."""
import json
from .lineup_report import write_view
from .check_flight_radar import LAB,load,metrics,save


def audit():
    prior,_=load('blackout')
    current,_=load('curve-context')
    assert current['tracking']==prior['tracking']
    assert metrics(current)==metrics(prior)
    assert current['motion']['analysis_eligible'] is False
    old,new=[next((LAB/(tag+'-worker')).glob('auto_1658021*')) for tag in ('blackout','curve-context')]
    checked=[]
    for name in ('lineup-players','lineup-ball','lineup-control','camera-control','marker-links','pass-proposals'):
        assert (new/(name+'.json')).read_bytes()==(old/(name+'.json')).read_bytes(),name
        checked.append(name)
    motion=current['motion']
    spans=[s for s in motion['spans'] if s['method']=='camera curve']
    assert {(s['key'][0],s['left'],s['right']) for s in spans}=={
        (4,1694,1710),(6,1835,1859),(7,5303,5326),(12,5130,5141)}
    assert motion['curve_windows']==len(spans)
    original=current['tracking']['frames'][1837]['team']
    assert next(p[1:3] for p in original if p[0]==6)==[176,64]
    patch=next(p[1:3] for p in motion['replacements']['1837'] if p[0]==6)
    playback=json.loads((new/'playback.json').read_text())
    native=[p['start'] for p in playback['joint'] if p['start'] in {s['left'] for s in spans}]
    result=dict(spans=spans,unchanged=checked,corrected=patch,native=native)
    save(LAB/'curve-check.json',result)
    from .hud_context import annotate
    coverage=json.loads((new/'match_analysis.json').read_text())['coverage']
    contexts=current['motion']['hud_losses']
    assert len(contexts)==13 and annotate(current,coverage)==contexts
    assert any(p.get('follow') and p['start']==5130 for p in playback['joint'])
    write_view(current,LAB/'curve-review.html')
    print(checked,patch,native)


if __name__=='__main__':audit()
