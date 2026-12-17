"""Replay a delayed fixture search on preserved public scoreboard observations."""
import json
from .baseline import LAB,digest,now,save
from .hls_streamer import search_opening
from .windows import evaluate


def check():
    path=LAB/'archive-2953177328-632.json'
    source=json.loads(path.read_text(encoding='utf8'))
    fixture=dict(home_team='WENELIZE UNITED',away_team='Siege',home_score=0,away_score=3)
    windows=evaluate(source['anchors'],fixture,('WNL','SGE'),source['step'])
    if len(windows)!=2 or any(not w['missing'] for w in windows):
        raise ValueError('Windows must stay unverified')
    observations={t:tuple(a[:3]) for t,*a in source['anchors']}
    rows=[]
    for phase in range(0,90,source['step']):
        visited=[]
        def read(t):
            visited.append(t)
            return observations.get(t)
        estimate=812+phase
        result=search_opening(read,estimate-360,estimate+1800,estimate,
                              ('WENELIZE UNITED','Siege'),('WNL','SGE'))
        if (not result or result['tags']!=['WEN','SG'] or not 0<=2037-result['offset']<=45
                or len(visited)!=len(set(visited))):
            raise ValueError('Incorrect delayed start or duplicate probe')
        rows.append(dict(estimate=estimate,probes=len(visited),**result))
    return dict(utc=now(),source=digest(path),windows=windows,variants=rows,
                scope='One archive, repeated sampling offsets. Seek proposals only. No verified final score.')


if __name__=='__main__':
    data=check()
    save(LAB/'delayed-search.json',data)
    print(len(data['variants']),data['variants'][0])
