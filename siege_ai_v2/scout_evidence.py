"""Publish local, self-contained scouting evidence from verified replay revisions."""
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import sys


def roster(db, fixture):
    db.row_factory = sqlite3.Row
    fields={r[1] for r in db.execute("PRAGMA table_info(player_matches)")}
    shape=",position_idx,team_formation" if {"position_idx","team_formation"}<=fields else ""
    players = [dict(p) for p in db.execute(f"""
        SELECT vpg_user_id uid, username, team_name club, position, match_rating rating,
               goals, assists, shots, passes_made passes, tackles_made tackles, saves{shape}
        FROM player_matches WHERE match_id=? AND is_forfeit=0 ORDER BY team_name, username
    """, (fixture,))]
    if not players or len({p['uid'] for p in players}) != len(players):
        raise ValueError('Missing or ambiguous lineup')
    if any(type(p["uid"]) is not int or p["uid"]<=0 for p in players):
        raise ValueError("Missing participant ID")
    # Match SQLite NOCASE, including its non-ASCII behaviour. Resolve all
    # identities in one pass so a 22-player report has constant query count.
    names=json.dumps([p["username"] for p in players])
    aliases=db.execute("SELECT 1 FROM sqlite_master WHERE name='studio_aliases'").fetchone()
    sources=[("player_matches","username"),("player_meta","username")]
    if aliases:sources.append(("studio_aliases","handle"))
    query=" UNION ALL ".join(
        f"SELECT lower({column}),vpg_user_id FROM {table} WHERE {column} COLLATE NOCASE IN (SELECT value FROM json_each(?1))"
        for table,column in sources)
    ids={}
    for key,uid in db.execute(query,(names,)):
        if uid and uid>0:ids.setdefault(key,set()).add(uid)
    fields=("vpg_index","playstyle_tag","total_apps","confidence_tier")
    by_user={}
    fallback={}
    for row in db.execute("""SELECT lower(username),CASE WHEN json_valid(stats_summary_json)
            THEN json_extract(stats_summary_json,'$.account') END,
            vpg_index,playstyle_tag,total_apps,confidence_tier FROM player_ratings"""):
        target,key=(by_user,row[1]) if row[1] is not None else (fallback,row[0])
        target.setdefault(key,[]).append({field:row[field] for field in fields})
    keys=db.execute("SELECT lower(value) FROM json_each(?) ORDER BY key",(names,))
    for p,(name,) in zip(players,keys,strict=True):
        ratings=by_user.get(p["uid"],fallback.get(name,()))
        if name and ids.get(name)=={p["uid"]} and len(ratings)==1:p.update(ratings[0])
    return players


def report_context(db,fixture,*,history=None):
    """The complete and only database input for one rendered report."""
    from .scouting_profiles import earlier
    players=roster(db,fixture)
    histories=earlier(db,fixture,players,history)
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='studio_role_rows'").fetchone():
        # A player can have a different main role at the time of this
        # refresh. Show the current comparison for the listed role only.
        ids=json.dumps([p["uid"] for p in players])
        cards={(r["uid"],r["primary_pos"]):r for r in db.execute("""
            SELECT uid,primary_pos,vpg_index,playstyle_tag,total_apps
            FROM studio_role_rows WHERE uid IN (SELECT value FROM json_each(?))
        """,(ids,))}
        for p in players:
            for name in ("vpg_index","playstyle_tag","total_apps","confidence_tier"):
                p.pop(name,None)
            role=histories[p["uid"]]["role"]
            card=cards.get((p["uid"],role))
            if card:
                n=card["total_apps"]
                p.update(vpg_index=card["vpg_index"] or None,playstyle_tag=card["playstyle_tag"],
                         total_apps=n,confidence_tier="Medium" if n>=12 else "Low")
    match=db.execute("""SELECT home_team,away_team,home_score,away_score,kickoff_utc FROM fixtures
                         WHERE match_id=? AND status='complete' AND is_forfeit=0""",(fixture,)).fetchone()
    if (not match or match[0]==match[1] or len(players)!=22 or
            any(sum(p["club"]==name for p in players)!=11 for name in match[:2])):
        raise ValueError("unverified report fixture")
    return dict(fixture=fixture,players=players,histories=histories,match=dict(match))


def metres(ball):
    return [(ball[0]-14)*105/194, (ball[1]-11)*68/106]


def goal_aftermath(frames):
    """Keep the original mask for comparison while labelling post-goal footage."""
    after = {t for t,f in enumerate(frames) if f.get("live") and f.get("review_phase")=="post_goal"}
    for i,f in enumerate(frames):
        context = f.get('goal_context')
        if not context or not f.get('goal_region'):
            continue
        tick,score,shot,side,_ = context
        if not (score and side in (-1,1) and 0<=shot<i<=shot+60 and shot<=tick<=shot+60):
            continue
        # Leave the crossing itself in play. A confirmed net fit resolves
        # the boundary at 30 Hz, otherwise allow two ticks for the crossing.
        first = shot+2
        if 'net_fit' in frames[shot]:
            first = shot+math.ceil(frames[shot]['net_fit']['hit']/5)
        for t in range(first,i+1):
            if not frames[t]['live'] or frames[t].get('restart'):
                break
            after.add(t)
    return after


def tracking_gaps(frames):
    """Partition weak 6 Hz samples without changing the audit denominator."""
    after=goal_aftermath(frames)
    gaps=[]
    counts=[0,0]
    for i,f in enumerate(frames):
        if not f['live']:continue
        counts[int(i in after)]+=1
        weak=sum(p[3]==7 for side in ('team','other') for p in f[side])
        ball=f['ball'][2]==7
        if not (weak or ball):continue
        if (not gaps or f.get('cut') or gaps[-1]['end']!=i or
                gaps[-1]['after']!=(i in after) or gaps[-1]['ball']!=ball):
            gaps.append(dict(i=i,end=i,after=i in after,ball=ball,players=weak))
        gaps[-1]['end']=i+1
        gaps[-1]['players']=max(weak,gaps[-1]['players'])
    return dict(counts=counts,gaps=gaps)


def tracking_quality(frames):
    """Keep simultaneous coverage separate from direct observations."""
    live=players=ball=complete=direct=player_direct=ball_direct=run=longest=0
    for f in frames:
        if not f['live']:
            run=0
            continue
        live+=1
        states=[p[3] for side in ('team','other') for p in f[side]]
        if len(states)!=22 or not f.get('ball'):raise ValueError('Incomplete playback frame')
        good=7 not in states
        known=f['ball'][2]!=7
        players+=good
        ball+=known
        complete+=good and known
        seen=sum(s in (1,3,4) for s in states)
        player_direct+=seen
        ball_direct+=f['ball'][2] in (1,3,4)
        direct+=seen==22 and f['ball'][2] in (1,3,4)
        if f['cut']:run=0
        run=run+1 if good and known and not f.get('stop') else 0
        longest=max(run,longest)
    return dict(live=live,players=players,ball=ball,complete=complete,direct=direct,
                player_direct=player_direct,ball_direct=ball_direct,longest=longest)


def passages(frames, hz):
    """Select non-overlapping ball sequences. No player or possession attribution."""
    candidates = []
    after = goal_aftermath(frames)
    for i in range(len(frames)-2*hz):
        if any(t in after for t in range(i,i+2*hz+1)):
            continue
        seq = frames[i:i+2*hz+1]
        if any(not f['live'] or f.get('stop') or f.get('cut') or f.get('review_phase') or not f.get('ball')
               or f.get('throw_stage')
               or f.get('flight3d',{}).get('pan') or f.get('flight3d',{}).get('deflection')
               or f.get('flight3d',{}).get('aerial_touch')
               or f['ball'][2] == 7 for f in seq):
            continue
        direct = sum(f['ball'][2] in (1, 3, 4) for f in seq)
        if direct < 3:
            continue
        a, b = [metres(f['ball']) for f in (seq[0], seq[-1])]
        distance = math.dist(a, b)
        height = max((f.get('flight3d') or {}).get('z', 0) for f in seq)
        near = sum(p[3] != 7 and math.dist(a, metres(p[1:])) < 6
                   for side in ('team', 'other') for p in seq[0][side])
        label = ('Aerial movement' if height >= 1.5 else 'Lateral switch' if abs(a[1]-b[1]) >= 18
                 else 'Crowded release' if near >= 4 else 'Long movement')
        if distance >= 15:
            weakest=max(sum(p[3]==7 for side in ('team','other') for p in f[side]) for f in seq)
            candidates.append(dict(i=i, label=label, distance=round(distance), near=near,
                                   height=round(height, 1), direct=direct, a=a, b=b,weakest=weakest))
    selected = []
    for event in sorted(candidates, key=lambda e: (e['weakest']>0,-e['distance'])):
        if all(abs(e['i']-event['i']) >= 6*hz for e in selected):
            selected.append(event)
    return sorted(selected, key=lambda e: e['i'])


def scoreboard_cues(d,match,source=None):
    """Unverified OCR gives video navigation only. Never change the tracking mask."""
    if "source_screen" in d:
        return validate_cues(d["source_screen"],d,match)
    if source and source.parent.parent.name=="scouting-reconstructions":
        return validate_cues(json.loads((source.parent/"scoreboard.json").read_bytes()),d,match)
    files={1654168:'holdout-1654168.json',1654206:'disc-holdout.json'}
    if d['id'] not in files:return []
    from .baseline import LAB
    raw=json.loads((LAB/files[d['id']]).read_bytes())
    return validate_cues(raw,d,match)


def validate_cues(raw,d,match):
    c=raw['coverage']
    if (raw['mid'],raw['vod'],raw['start'],raw['frames'],raw['teams'])!=(
            d['id'],d['vod'],d['start'],len(d['frames']),[match['home_team'],match['away_team']]):
        raise ValueError('Scoreboard source mismatch')
    expected=[match['home_score'],match['away_score']]
    if not c['clock_complete'] or raw['expected']!=expected:
        raise ValueError('Incomplete scoreboard')
    scores=[0,0]
    cues=[]
    for event in c['score_changes']:
        i=round(event['timestamp_s']*d['fps'])
        scores[('HOME','AWAY').index(event['team'])]+=1
        if (event['score']!='-'.join(map(str,scores)) or not 0<=i<len(d['frames'])
                or cues and i<=cues[-1]['i']):
            raise ValueError('Invalid scoreboard transition')
        cues.append(dict(i=i,display=event['score']))
    if scores!=expected or c['last_score']!='-'.join(map(str,expected)):
        raise ValueError('Final score mismatch')
    return cues


def render(info):
    root = Path(__file__).parent
    view = (root/'scout_evidence.html').read_text('utf8')
    shared = (root/'shadow_review.html').read_text('utf8')
    sample = shared[shared.index('function sample(t)'):shared.index('function draw(n)')]
    for token, name in (('STYLE','scouting_board.css'),('REVIEW','scouting_annotations.js'),
                        ('CONTROLLER','scouting_controller.js'),('BOARD','scouting_board.js'),
                        ('SHEET','scouting_sheet.js')):
        view = view.replace('__'+token+'__', (root/name).read_text('utf8'))
    try:
        payload = json.dumps(info,sort_keys=True,separators=(',', ':'),allow_nan=False)
    except TypeError:
        # A ledger may mix numeric and string keys in the same object.
        payload = json.dumps(json.loads(json.dumps(info,allow_nan=False)),sort_keys=True,
                             separators=(',', ':'),allow_nan=False)
    payload = payload.replace('<', r'\u003c')
    return view.replace('__SAMPLE__',sample).replace('__DATA__',payload)


def publish(source, database, *, signals=None, screen=None, context=None):
    from .scouting_actions import decode
    from .scouting_space import windows
    from .scouting_lobby import evidence
    raw = (source/'timeline.json').read_bytes()
    manifest = json.loads((source/'manifest.json').read_bytes())
    d = json.loads(raw)
    if (hashlib.sha256(raw).hexdigest() != manifest['revision'] or d['id'] != manifest['fixture']
            or len(d['frames']) != manifest['frames'] or type(d['id']) is not int or d['fps'] != 6):
        raise ValueError('Invalid tracking revision')
    if context is None:
        db=sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True)
        try:
            db.execute("BEGIN")
            context=report_context(db,d["id"])
        finally:
            db.close()
    if context["fixture"]!=d["id"]:raise ValueError("wrong fixture for this report")
    players=context["players"]
    histories=context["histories"]
    match=context["match"]
    info = {k: d.get(k) for k in ('id','vod','start','fps','projection_model','motion_guides',
                                  'persistent_slots','pitch_first','continuous','periods','peer_vod')}
    fields = 'live cut stop team other ball motion30 contact_motion flight3d camera_pose transform reset_link throw_pixel throw_stage supplemental_pose review_phase track_dispute context_bounds placement_check'.split()
    goals = sorted({(f['goal_context'][2],f['goal_context'][1])
                    for f in d['frames'] if f.get('goal_region') and f.get('goal_context')})
    flights=[]
    for i,f in enumerate(d['frames']):
        if 'touch_fit' in f:
            end=f['touch_fit'][0]
            label='Aerial contest and second flight'
        elif 'deflection_fit' in f:
            end=f['deflection_fit'][0]
            label='High ball and clearance'
        elif 'pan_fit' in f:
            end=f['pan_fit']['end']
            label='Reconstructed flight'
        else:continue
        arc=d['frames'][i:end+1]
        height=max(max([r['flight3d']['z']]+[s[2] for s in r['flight3d'].get('samples',[])]) for r in arc)
        flights.append(dict(i=i,end=end,label=label,height=round(height,1),
                            distance=round(math.dist(metres(f['ball']),metres(arc[-1]['ball'])))))
    info.update(players=players, histories=histories, match=match, revision=manifest['revision'],sensor_mode=d.get('sensor_mode'),
                lobby=evidence(d,players,match,source.parent.parent),
                scoreboard=scoreboard_cues(d,match,source),
                throws=[dict(i=f['throw_fit'][3],label='Throw-in') for f in d['frames'] if 'throw_fit' in f],
                goals=[dict(i=i, score=score, rebound='net_fit' in d['frames'][i])
                       for i,score in goals],
                aftermath=sorted(goal_aftermath(d['frames'])),
                actions=decode(d['frames'],goal_aftermath(d['frames'])) if d.get('persistent_slots') else None,
                tracking=tracking_gaps(d['frames']),flights=flights,
                quality=tracking_quality(d['frames']),
                events=passages(d['frames'], int(d['fps'])),
                frames=[{k:f[k] for k in fields if k in f} for f in d['frames']])
    if info['actions']:
        from .scouting_contacts import analyse,measurement_folder
        rows=None
        if signals:
            from .state_capture import load as load_measurements
            from .recovery_overlay import remove
            from .source_alignment import corrected
            from .recovery_appearance import apply
            aligned=corrected(load_measurements(d,measurement_folder(source)),signals)
            rows,_=remove(apply(aligned,signals),[f['live'] for f in d['frames']])
        info['actions']['contacts'],trace = analyse(source,d,info['actions'],info['aftermath'],
                                                     rows=rows,return_trace=True)
        info['actions']['movement'] = windows(d['frames'], info['actions']['spells'])
        from .scouting_response import responses
        info['actions']['responses'] = responses(d['frames'],info['actions'],info['aftermath'])
        from .scouting_opportunities import context as opportunity_context
        info['actions']['context'] = opportunity_context(info)
        from .scouting_crossings import near_controls
        info['actions']['crossings']=near_controls(d["frames"],info["actions"]["spells"])
        from .scouting_identity import fragments
        from .scouting_links import link
        spans = list(fragments(d['frames']))
        for case in info['actions']['context']['cases']:
            case['reviewable']=any(k==case['slot'] and a<=case['start']-12 and b>=case['start']+13
                                   for a,b,k in spans)
        focus={}
        if signals:
            from .recovery_focus import build as identify
            from .recovery_roles import analyse as diagrams
            clubs={p['uid']:(match['home_team'],match['away_team']).index(p['club']) for p in players}
            info['diagrams']=diagrams(screen,players,clubs)
            info['nameplates'],focus=identify(d,rows,signals,spans,clubs,players=players,
                                               lobby=info['lobby'],diagrams=info['diagrams'])
        else:
            info['nameplates'] = link(source,d,manifest['revision'],players,match,spans)
        if context.get("withdrawn"):
            from .scouting_withdrawals import suppress
            suppress(info["nameplates"],context["withdrawn"],[p["uid"] for p in players],len(d["frames"]))
        from .scouting_control import decode as controls
        info["control"]=controls(d["frames"],trace,focus,info["aftermath"],
                                 projection=d.get("projection_model"))
        if signals:
            from .scouting_observation import clock_for
            from .scouting_tactics import analyse as tactics
            from .scouting_incidents import bind
            info["tactics"]=tactics(d["frames"],info["control"],info["nameplates"],
                                    clubs,spans,clock_for(source,d),finishes=bind(d,info["scoreboard"]),
                                    players=players)
            from .scouting_context import score_context
            score_context(info)
        for spell in info['actions']['spells']:
            spell['reviewable'] = any(slot==spell['slot'] and a<=spell['start'] and b>=spell['end']
                                      for a,b,slot in spans)
    page = render(info)
    folder = database.parent/'scouting-evidence'/str(d['id'])
    folder.mkdir(parents=True, exist_ok=True)
    from .scouting_summary import save
    save(folder,info)
    temp = folder/'index.tmp'
    temp.write_text(page, encoding='utf8')
    temp.replace(folder/'index.html')
    for side in ('home','away'):
        (folder/f'{side}.html').write_text(
            f"""<!doctype html><meta charset=utf-8><meta http-equiv=refresh content="0;url=index.html#{side}">""", encoding='utf8')
    for p in players:
        (folder/f"player-{p['uid']}.html").write_text(
            f"""<!doctype html><meta charset=utf-8><meta http-equiv=refresh content="0;url=index.html#u{p['uid']}">""", encoding='utf8')
    print(folder, len(players), len(info['events']))
    from collections import Counter
    names=info.get('nameplates') or {}
    return dict(Counter(r['uid'] for r in names.get('intervals',[])+names.get('controller_leads',[])))


if __name__ == '__main__':
    database, *sources = map(Path, sys.argv[1:])
    for source in sources:
        publish(source, database)
