"""Replay final observed frames from both worker routes, without video inference."""
import json
from time import perf_counter
from types import SimpleNamespace as Record
from .baseline import LAB,save
from .continuity import audit,describe
from .coverage import reconstruction_coverage


def replay(file):
    v=json.loads(file.read_text())
    frames=[]
    cuts=set()
    for i,f in enumerate(v['frames']):
        if f['cut']:cuts.add(i)
        def team(key,side):
            # Candidate labels in the viewer are deliberately excluded.
            return [Record(track_id=tid,x_m=x,y_m=y,team=side,source='observed',
                           username='' if name.endswith(' ?') else name)
                    for tid,x,y,_,name,_ in f[key]]
        b=f['b']
        frames.append(Record(frame_idx=i,timestamp_s=f['t'],is_live=f['vis'],
            home_players=team('h','HOME'),away_players=team('a','AWAY'),
            ball=Record(x_m=b[0],y_m=b[1],source=f.get('ball_source','observed')) if b else None))
    actual=reconstruction_coverage(frames)
    original=v['coverage']['reconstruction']
    assert json.loads(json.dumps(actual))==original
    start=perf_counter()
    report,_=audit(frames,cuts,v['fps'])
    elapsed=perf_counter()-start
    assert report['live_samples']==original['live_samples']
    assert report['ball']['ball_missing']==original['live_samples']-original['ball_samples']
    print(v['source']['match_id'],round(elapsed,3),describe(report),report['suspect_tracks'])
    result=dict(match=v['source']['match_id'],seconds=round(elapsed,3),report=report)
    if 'ball_source' not in v['frames'][0]:
        from .continuity import split_camera
        def positions():
            return [[(p.x_m,p.y_m,p.team) for p in f.home_players+f.away_players] for f in frames]
        before=positions()
        result['splits']=split_camera(frames,cuts)
        after,suspect=audit(frames,cuts,v['fps'])
        assert not suspect and positions()==before
        assert reconstruction_coverage(frames)==actual
        assert not split_camera(frames,cuts)
        after['camera_splits']=result['splits']
        result['after']=after
        print(result['splits'],describe(after))
    else:
        from .check_flight_radar import load
        from .radar_world import reconstruct
        from .radar_route import quality
        data,detail=load('icon')
        assert v['source']['match_id']==data['match_id']
        rebuilt=reconstruct(data,detail,(1280,720))
        assert quality(rebuilt)
        for f,ref in zip(rebuilt.frames,v['frames'],strict=True):
            for side,key in ((f.home_players,'h'),(f.away_players,'a')):
                assert sorted((p.x_m,p.y_m) for p in side)==sorted(tuple(p[1:3]) for p in ref[key])
            if f.control_track is not None:
                assert sum(p.track_id==f.control_track for p in f.home_players+f.away_players)==1
        def links(actors):
            return {(a['vpg_user_id'],a['symbol'],a['role'],i) for a in actors.values() for i in a['samples']}
        old,new=links(v['candidate_tracks']),links(rebuilt.identities)
        assert new<=old and len(new)==rebuilt.summary['candidate_total']
        for tid,actor in rebuilt.identities.items():
            for i in actor['samples']:
                f=rebuilt.frames[i]
                assert sum(p.track_id==tid and p.role_label==actor['role'] for p in f.home_players+f.away_players)==1
        after,suspect=audit(rebuilt.frames,rebuilt.cuts,v['fps'])
        assert not suspect
        after['radar_splits']=rebuilt.summary['continuity_splits']
        from .radar_route import changes
        from .radar_profiles import profiles
        from .match_evidence import build
        from .runner_review import build as runners
        ledger,roster=data['control'],data['players']
        events=changes(ledger,rebuilt.frames,roster,rebuilt.identities)
        for i,event in enumerate(events,1):event['event_id']=i
        candidates=profiles(rebuilt,ledger,roster,events)
        assert all(not p['identity_supported'] for p in candidates.values())
        log=build(rebuilt,ledger,roster,candidates,events)
        review=runners(rebuilt,ledger,log,data)
        assert len(log['players'])==22
        assert sum(p['observed_samples'] for p in log['players'])==len(new)
        assert all(sum(b-a for a,b,*_ in p['intervals'])==len(frames) for p in log['players'])
        result.update(players=len(log['players']),transitions=len(events),runs=review['counts'])
        result.update(after=after,splits=rebuilt.summary['continuity_splits'],
                      previous_candidates=len(old),retained_candidates=len(new))
        print(result['splits'],describe(after),len(old)-len(new),'candidate labels withheld')
    return result


if __name__=='__main__':
    save(LAB/'continuity-audit.json',[replay(next((LAB/tag).glob('auto_*/match_analysis.json')))
                                       for tag in ('icon-worker','star-integrated')])
