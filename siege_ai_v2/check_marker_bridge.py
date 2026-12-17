"""Mask radar dots after lens calibration. Conditional on the original camera tracks."""
import json
from collections import Counter
from .baseline import LAB, save
from .marker_bridge import bridge,prepare
from .motion_bench import summary
from .replay_motion import between,distance


def evaluate(data):
    tr = data['tracking']
    frames = tr['frames']
    ctx = prepare(data)
    cuts = set(data['motion']['boundaries'])
    start = data['projection']['fit']['last'] + 1
    scores = {}
    actual = Counter()
    gaps = 0
    for player in data['player_log']['players']:
        position = player.get('position_review') or {}
        for gap in position.get('bridges', []):
            gaps += 1
            actual[player['uid']] += len(gap['points'])
            assert not gap['action_eligible']
            assert all(not any(r[0]==position['symbol'] for r in frames[i]['team'])
                       for i in range(gap['first']+1,gap['last']))
    for length in (1,2,3,4):
        count = accepted = 0
        errors,linear,fused = [],[],[]
        masked = list(frames)
        test = dict(tr,frames=masked)
        for a in range(start,len(frames)-1-length):
            b = a + length + 1
            if cuts.intersection(range(a,b+1)):
                continue
            for k,_,_,seg,q in frames[a]['team']:
                if q<.82 or (a+1,k) not in ctx[2]:
                    continue
                points = [[r for r in frames[t]['team'] if r[0]==k] for t in range(a,b+1)]
                if not all(len(z)==1 and z[0][3]==seg and z[0][4]>=.82 for z in points):
                    continue
                count += 1
                for i in range(a+1,b):
                    masked[i] = dict(frames[i],team=[p for p in frames[i]['team'] if p[0]!=k])
                guess = bridge(test,ctx,k,a,b,cuts)
                masked[a+1:b] = frames[a+1:b]
                if not guess:
                    continue
                accepted += 1
                assert all(i<=a or i>=b for i in guess['sightings'])
                for j,p in enumerate(guess['points'],1):
                    ref = points[j][0][1:3]
                    errors.append(distance(guess["projections"][j-1],ref))
                    fused.append(distance(p,ref))
                    linear.append(distance(between(points[0][0][1:3],points[-1][0][1:3],j/(b-a)),ref))
        scores[length] = dict(eligible=count,accepted=accepted,camera=summary(errors),linear=summary(linear),combined=summary(fused))
    return dict(match=data['match_id'],track=data['track_key'],after_calibration=start,by_player=actual,
                gaps=gaps,projected=sum(actual.values()),tests=scores,
                reference='Radar dots on existing tracks. Windows can overlap. No independent identity verification.')


if __name__ == '__main__':
    data = json.JSONDecoder().raw_decode((LAB/'player-log.html').read_text(encoding='utf8').split('const data=')[1])[0]
    result = evaluate(data)
    save(LAB/'marker-bridge-check.json',result)
    print(result)

