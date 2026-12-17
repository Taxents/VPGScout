"""One-to-one checks at reviewed moments only. Unlabeled time is unknown."""
import json
from .baseline import LAB,save


def reviewed_changes(review,predictions,tolerance=1.):
    used=set()
    rows=[]
    for e in review['events']:
        t=review['offsets'][e['period']-1]+e.get('corrected_s',e['s'])
        side=('HOME','AWAY')[e['after']]
        candidates=[(abs(p['timestamp_s']-t),i) for i,p in enumerate(predictions)
                    if i not in used and abs(p['timestamp_s']-t)<=tolerance and p['team']==side]
        row=dict(id=e['id'],timestamp_s=t,state=e['state'],side=side,predicted_s=None)
        if candidates:
            _,i=min(candidates)
            used.add(i)
            row['predicted_s']=predictions[i]['timestamp_s']
        rows.append(row)
    positive=[r for r in rows if r['state']=='regain']
    return dict(reviewed=len(positive),matched=sum(r['predicted_s'] is not None for r in positive),
                predictions=len(predictions),moments=rows,tolerance_s=tolerance)


def load(path):
    return json.loads((LAB/path).read_text(encoding='utf8'))


def playback(review):
    """Keep only display coordinates from the matching local development run."""
    if review['fixture']['match_id']!=1653934 or not (LAB/'gpu-match/match_analysis.json').is_file():
        return None
    data=load('gpu-match/match_analysis.json')
    if (data['source']['match_id']!=review['fixture']['match_id'] or
            [data['home_team'],data['away_team']]!=review['clubs'] or
            review['offsets']!=[0,480] or data['fps']!=6 or len(data['frames'])!=5838):
        return None
    def coords(players):
        return [[round(p[1],1),round(p[2],1)] for p in players]
    return dict(fps=data['fps'],frames=[
        [coords(f['h']),coords(f['a']),f['b'],f['m']] if f['vis'] else None
        for f in data['frames']])


def compare():
    review=load('review.json')
    full=load('gpu-match/match_analysis.json')
    if (full['source']['match_id']!=review['fixture']['match_id'] or
            abs(full['duration_s']-sum(f['duration'] for f in load('pilot.json')['files']))>1):
        raise ValueError('Different fixture or duration')
    result=reviewed_changes(review,full['possession']['turnovers'])
    result.update(revision=review['revision'],coverage=full['coverage']['checks'])
    old=load('gpu-60/match_analysis.json')
    new=load('gpu-60-optimized/match_analysis.json')
    keys=['frames','possession','events','player_telemetry','coverage']
    result['minute_equal']={k:old[k]==new[k] for k in keys}
    save(LAB/'pilot-comparison.json',result)
    print(result)


if __name__=='__main__':
    compare()
