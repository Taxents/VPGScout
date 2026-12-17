"""Rebuild review-only player logs without modifying the original worker run."""
import json
from collections import Counter
from .baseline import LAB,save
from .radar_world import reconstruct
from .radar_profiles import profiles
from .radar_route import changes
from .match_evidence import build


def run():
    root=LAB/'radar-worker'/json.loads((LAB/'radar-worker.json').read_text())['run_id']
    data=json.JSONDecoder().raw_decode((root/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
    detail=json.loads((root/'camera-control.json').read_text())
    source=json.loads((root/'match_analysis.json').read_text(encoding='utf8'))
    ledger=data['control']
    roster=data['players']
    world=reconstruct(data,detail)
    assert source['coverage']['radar_world']['track_key']==ledger['track_key']
    assert json.loads(json.dumps(world.identities))==source['candidate_tracks']
    events=source['events']
    before=Counter(e['action'] for e in events if e.get('candidate_vpg_user_id'))
    gains={r['control_event']:r for r in changes(ledger,world.frames,roster,world.identities)}
    for e in events:
        if e['action'] not in ('POSSESSION_WON','POSSESSION_LOST'):continue
        row=gains[e['control_event']]
        assert row['control_key']==e['control_key']
        prefix='previous_' if e['action']=='POSSESSION_LOST' else ''
        e['candidate_vpg_user_id']=row[prefix+'candidate_vpg_user_id']
        e['player_username']=row['previous_player' if prefix else 'player_username']
    candidates=profiles(world,ledger,roster,events)
    log=build(world,ledger,roster,candidates,events)
    assert len(log['players'])==22
    assert len({p['uid'] for p in log['players']})==22
    for p in log['players']:
        cursor=0
        observed=0
        for start,end,track,state in p['intervals']:
            assert start==cursor and end>start
            if track is not None:observed+=end-start
            cursor=end
        assert cursor==log['samples'] and observed==p['observed_samples']
    assert all(c['loss_responsibility'] is None and c['decisive_intervention'] is None for c in log['changes'])
    report=dict(fixture=log['match_id'],track_key=log['track_key'],control_key=log['control_key'],
                players=len(log['players']),candidate_players=len(candidates),samples=log['samples'],
                players_with_observations=sum(p['observed_samples']>0 for p in log['players']),
                changes=len(log['changes']),before=before,
                after=Counter(e['action'] for e in events if e.get('candidate_vpg_user_id')))
    from .review_index import attach
    from .lineup_report import write_view
    from .replay_motion import build as motion
    from .check_motion import browser_test
    data['motion']=motion(data,detail)
    from .ball_timeline import decode
    data['ball_timeline']=decode(detail,ledger)
    from .exchange_review import audit
    data['exchange_review']=audit(detail,ledger)
    from .position_review import build as add_positions
    add_positions(data,world,log)
    report['positions']={p['uid']:dict(samples=r['samples'],windows=len(r['clips']),basis=r['basis'])
                         for p in log['players'] if (r:=p.get('position_review'))}
    clips=[w for p in log['players'] for w in p.get('position_review',{}).get('clips',[])]
    report['movement']=dict(windows=len(clips),by_type=Counter(w['kind'] for w in clips),
        control_throughout=sum('control' in w for w in clips),
        any_control=sum('control_samples' in w for w in clips),
        adjacent_control=sum('prior' in w or 'next' in w for w in clips),
        near_change=sum('changes' in w for w in clips),
        distinct_changes=len({e['event'] for w in clips for e in w.get('changes',[])}))
    for w in clips:
        start,end=w['first'],w['last']
        ticks=[start,end]+[w[t][0] for t in ('prior','next') if t in w]
        for e in w.get('changes',[]):ticks.extend([e['first'],e['last']])
        assert all(world.frames[i].is_live and (i==min(ticks) or i not in world.cuts)
                   for i in range(min(ticks),max(ticks)+1))
    print(report['movement'],flush=True)
    lanes=log['lane_review']
    routes=lanes['routes']
    report['lanes']=dict(counts=lanes['counts'],eligible=lanes['eligible_samples'],controls=lanes['control_samples'],
        spells=len({r['span'] for r in routes}),screen_candidates=sum(bool(r['screen_uid']) for r in routes),
        target_candidates=sum(bool(r['receiver_uid']) for r in routes),
        camera_only_origin=sum(r['camera_samples']==len(r['geometry']) for r in routes),
        single_with_alternative=sum(r['kind']=='One visible screen' and r['other_routes']>0 for r in routes))
    for r in routes:
        assert len(r['geometry'])==r['last']-r['first']+1
        for i,points in enumerate(r['geometry'],r['first']):
            f=world.frames[i]
            assert f.is_live and f.control_track==r['controller_track'] and f.ball.source in ('both','camera_contact')
            assert i in ledger['spans'][r['span']]['samples'] and (i==r['first'] or i not in world.cuts)
            assert len(points)==3+r['other_routes']
            assert all(p is None or 0<=p[0]<=105 and 0<=p[1]<=68 for p in points)
            for role in ('screen','receiver'):
                if not r[role+'_uid']:continue
                p,=[p for p in log['players'] if p['uid']==r[role+'_uid']]
                assert any(a<=i<b and t==r[role+'_track'] for a,b,t,_ in p['intervals'])
    print(report['lanes'],flush=True)
    from .exchange_review import attach_pressure
    attach_pressure(data['exchange_review'],world,ledger,data['players'])
    log['exchange_review']=data['exchange_review']
    attach(data,log)
    assert all(not p.get('exchanges',{}).get('gains') for p in data['review_players'])
    assert not any(e.get('candidate_vpg_user_id') for e in events if e['action']=='POSSESSION_WON')
    from .control_ledger import interruptions
    data['interruptions']=interruptions(detail,ledger)
    output=LAB/'player-log.html'
    write_view(data,output)
    browser_test(output,require_log=True)
    save(LAB/'match-log-rebuilt.json',log)
    save(LAB/'match-log-check.json',report)
    print(report)


if __name__=='__main__':run()
