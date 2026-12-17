"""Rebuild paired playback from the recorded worker observations, CPU only."""
from copy import deepcopy
from .check_flight_radar import LAB, load, rows
from .lineup_report import write_view
from .desktop_motion import paired_playback
from .replay_motion import build


def check():
    data,d=load('icon')
    old=data.pop('motion')
    evidence=deepcopy(data)
    data['motion']=build(data,d)
    # Reproduce the historical baseline before partial-end recovery.
    from unittest.mock import patch
    with patch('siege_ai_v2.partial_joint.recover',return_value=[]), patch('siege_ai_v2.radar_edge.recover',return_value=[]):
        layer=paired_playback(data,d['live'],rows('paired-radar'),d,interleaved=rows('interleaved'))
    assert {k:v for k,v in data.items() if k!='motion'}==evidence
    layer['hud_losses']=old['hud_losses']
    added=[s for s in layer['spans'] if s['method']=='camera and disc centres']
    print([(s['key'],s['left'],s['right'],len(s['marked']),len(s['ticks'])) for s in added])
    assert layer['analysis_eligible'] is False
    assert {s['left'] for s in added}=={2325,2348,3115}
    assert layer['counts']['team']==old['counts']['team']+87
    for i,fr in old['fills'].items():
        assert all(p in layer['fills'][int(i)]['team'] for p in fr['team'])
    write_view(data,LAB/'centre-review.html')


if __name__=='__main__':check()

