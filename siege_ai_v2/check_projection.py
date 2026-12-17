"""Within-match projection diagnostic. This is a radar agreement test, not tracking ground truth."""
import json,math
from statistics import median
from pathlib import Path
from .baseline import LAB,save
from .ball_data import read
from .check_identity import report
from .check_control import audit
from .lineup_report import render
from .pitch_projection import locations


def stats(values):
    if not values:return dict(samples=0)
    values=sorted(values)
    return dict(samples=len(values),median=round(median(values),3),
                p95=round(values[math.ceil(.95*len(values))-1],3),over_five=sum(v>5 for v in values))


def accuracy(data,world=None):
    proj=data['projection']
    fit=proj['fit']
    tr=data['tracking']
    def held(lens):
        rows=locations(data,compare=True,lens=lens)
        return {(r['sample'],r['symbol']):r for r in rows if r['sample']>fit['last']}
    baseline=held(0)
    new=held(fit['lens'])
    shared=new.keys()&baseline.keys()
    if not shared or any(r['symbol'] in r['anchors'] for r in new.values()):raise ValueError('Leaked colour')
    def errors(d):return stats([d[k]['distance'] for k in shared])
    if errors(new)['median']>=errors(baseline)['median']:raise ValueError('No projection improvement')
    result=dict(fit=fit,flat_same_samples=errors(baseline),corrected_same_samples=errors(new),
                all_later=stats([r['distance'] for r in new.values()]),
                available=len(proj['locations']),by_role={p['role']:len(p.get('camera_locations',[]))
                    for p in data['review_players']})
    if world:
        if (len(world['frames'])!=len(tr['frames']) or world['fps']!=tr['fps'] or
                world['source']['offset_s']!=tr['start'] or world['source']['match_id']!=data['match_id']
                or world['source']['url']!='https://www.twitch.tv/videos/'+data['vod']):raise ValueError('Different worker')
        distances=[]
        missing=0
        for (i,k),r in new.items():
            f=world['frames'][i]
            if abs(f['t']-i/tr['fps'])>.002:raise ValueError('Bad alignment')
            coords=[[14+x*194/105,11+y*106/68] for _,x,y,*_ in f['ha'[tr['side']]]]
            if coords:distances.append(min(math.dist(r['reference'],xy) for xy in coords))
            else:missing+=1
        result.update(nearest_same_team=stats(distances),no_team_position=missing)
    return result


def verify(full=False):
    def rendered(name):
        text=(LAB/(name+'.html')).read_text(encoding='utf8')
        return json.JSONDecoder().raw_decode(text.split('const data=',1)[1])[0]
    screen=rendered('sequence-lineup')
    result=dict(screen=accuracy(screen),units='Radar pixels, 194 by 106. Later samples exclude calibration frames.',
        method='The radar colour under test is withheld from the frame transform. Same footage, no external ground truth.')
    if full:
        s=read('sequence-worker.json')
        source='sequence-worker/'+s['run_id']
        data=report(LAB/source)
        d=read(source+'/camera-control.json')
        for k in ('match_id','vod','players','clubs','model'):
            if data[k]!=screen[k]:raise ValueError('Wrong full report')
        if data['tracking']['frames']!=screen['tracking']['frames']:raise ValueError('Different radar')
        render(data,LAB/'sequence-full-lineup.html',d)
        labels=json.loads(Path(__file__).with_name('control_labels.json').read_text(encoding='utf-8-sig'))
        checks=audit('sequence-full',labels)
        for e,row in zip(data['control']['events'],checks['events'],strict=True):
            if (e.get('sequence') or not e['reason']) and row['result']!='switch':
                raise ValueError('Recheck proposal at '+str(e['vod_s']))
            row['sequence']=e.get('sequence',{}).get('method')
        save(LAB/'sequence-full-audit.json',dict(checks,summary=data['summary']))
        result['full']=accuracy(data,read(source+'/match_analysis.json'))
    save(LAB/'projection-audit.json',result)
    print(result)


if __name__=='__main__':
    import sys
    verify('--full' in sys.argv)

