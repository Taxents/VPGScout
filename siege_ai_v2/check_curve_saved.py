"""Prepare an additive desktop cache for the archived replay's own timeline."""
from .check_interleaved import inputs,LAB,APP,paired_playback,export,build,save,json
from .baseline import digest


def run():
    data,d,raw,temp=inputs()
    data['motion']=build(data,d)
    # Reproduce the historical baseline before partial-end recovery.
    from unittest.mock import patch
    with patch('siege_ai_v2.partial_joint.recover',return_value=[]), patch('siege_ai_v2.radar_edge.recover',return_value=[]):
        motion=paired_playback(data,d['live'],raw,d,interleaved=temp)
    name='auto_1658021_atlantico_cf_vs_siege_at_4970'
    src=APP/'dist/runs'/name/'match_analysis.json'
    baseline=LAB/'native-joint-saved-cache.json'
    current=json.loads(baseline.read_text())
    trial=json.loads(json.dumps(export(src,data,motion)))
    assert all(current[k]==trial[k] for k in ('run','source_crc','side','count','cuts'))
    for key in ('joint','balls'):
        assert all(p in trial[key] for p in current[key])
        current[key].extend(p for p in trial[key] if p not in current[key])
    assert len(set(i for i,p in current['balls']))==len(current['balls'])
    current['balls'].sort()
    current['ball_stops']=sorted(set(current['ball_stops'])|set(trial['ball_stops']))
    baseline_curve=json.loads((LAB/'icon-saved-cache.json').read_text())
    assert all(v==current[k] for k,v in baseline_curve.items() if k!='joint')
    additions=[p for p in current['joint'] if p not in baseline_curve['joint']]
    assert all(p in current['joint'] for p in baseline_curve['joint'])
    print('New paths',[(p['start'],len(p['points'])) for p in additions])
    save(LAB/'centre-saved-cache.json',current)
    print(len(current['joint']),len(current['balls']),digest(src))


if __name__=='__main__':run()
