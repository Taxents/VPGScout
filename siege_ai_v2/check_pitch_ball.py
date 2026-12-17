"""Mask radar dots without removing camera observations or altering source files."""
import json
from collections import Counter, defaultdict
from .baseline import LAB, save
from .motion_bench import summary
from .pitch_ball import project_camera, infer
from .replay_motion import build, distance


def benchmark(data, detail):
    frames = data['tracking']['frames']
    raw = {i:f['ball'] for i,f in enumerate(frames) if f['ball']}
    fps = detail['fps']
    projected, supported, blocked = project_camera(data, detail)
    tests = {}
    for gap in (1, 2, 4, 8):
        errors = defaultdict(list)
        pooled = []
        counts = Counter()
        outliers = []
        # Every observed target is hidden once. Stagger the windows so that
        # each target can be near either end or the middle of a longer gap.
        width = gap + 4
        for phase in range(width):
            kept = {i:p for i,p in raw.items() if (i-phase)%width >= gap}
            predictions, _ = infer(kept, projected, supported, blocked, fps)
            for i,truth in raw.items():
                if (i-phase)%width != (i//width)%gap:
                    continue
                assert i not in kept
                period = 'early' if i <= data['projection']['fit']['last'] else 'late'
                counts[period] += 1
                if i not in predictions:
                    continue
                xy,method,a,b = predictions[i]
                assert a <= i <= b and not blocked.intersection(range(a,b+1))
                error = distance(xy,truth)
                errors[period,method].append(error)
                pooled.append(error)
                if error > 4:
                    outliers.append([i, method, round(error,2)])
        assert sum(counts.values()) == len(raw)
        tests[gap] = dict(targets=dict(counts), pooled=summary(pooled), over_four=sorted(outliers),
                          errors={f'{p} {k}':summary(v) for (p,k),v in errors.items()})
    motion = build(data,detail)
    methods = Counter()
    seen = set()
    for span in motion['spans']:
        if span['kind'] != 'ball':
            continue
        a,b = span['left'], span['right']
        for i in ([a] if a == b else range(a+1,b)):
            assert i not in seen and i not in raw and motion['fills'][i]['ball']
            seen.add(i)
            methods[span['method']] += 1
    assert len(seen) == motion['counts']['ball']
    return dict(conflicts=sorted(motion['ball_conflicts']),match=data['match_id'], track=data['track_key'], raw=len(raw), additions=dict(methods),
                reference='Hidden broadcast radar dots, metres. No independent ground truth.', tests=tests)


if __name__ == '__main__':
    root = LAB/'radar-worker'/json.loads((LAB/'radar-worker.json').read_text())['run_id']
    data = json.JSONDecoder().raw_decode((LAB/'player-log.html').read_text(encoding='utf8').split('const data=')[1])[0]
    detail = json.loads((root/'camera-control.json').read_text())
    report = benchmark(data,detail)
    save(LAB/'pitch-ball-check.json',report)
    print(report['additions'], report['tests'][1])

