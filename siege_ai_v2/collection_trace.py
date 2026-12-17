"""Short local contact chains for review. Never extend the control ledger."""
from math import dist
from .roster_evidence import unique_members, member_on


def xy(point):
    return point.x_m, point.y_m


def body(frame, team, tid):
    matches = [p for p in frame.home_players + frame.away_players if p.track_id == tid]
    if len(matches) == 1 and matches[0].team == team and matches[0].source in ('camera_foot', 'radar'):
        return matches[0]


def endpoint(world, span, arriving, fps, members, blocked):
    ticks = span['samples'][:2] if arriving else span['samples'][-2:]
    if len(ticks) != 2 or not 0 < ticks[1] - ticks[0] <= .36 * fps:
        return
    a, b = ticks
    tid = world.frames[a].control_track
    if tid is None:
        return
    last = None
    for i in range(a, b + 1):
        f = world.frames[i]
        p = body(f, span['team'], tid)
        if not f.is_live or i in blocked or (i > a and i in world.cuts) or not p:
            return
        if last and dist(last, xy(p)) > 1 + 12 / fps:
            return
        if f.control_track not in (None, tid):
            return
        if i in ticks and (f.control_track != tid or not f.ball or f.ball.source not in ('both', 'camera_contact')):
            return
        last = xy(p)
    actor = world.identities.get(tid)
    uid = None
    if actor and member_on(members, span['team'], actor['vpg_user_id']) and all(
            i in actor['samples'] for i in range(a, b + 1)):
        uid = actor['vpg_user_id']
    return dict(team=span['team'], track_id=tid, samples=ticks, candidate_uid=uid,
                marker=actor['symbol'] if uid else None)


def movement(world, start, collector, fps, contacts, blocked):
    """Walk backwards from two direct contacts. Only retain an uninterrupted suffix."""
    a = collector['samples'][0]
    team, tid = collector['team'], collector['track_id']
    first = world.frames[a]
    p = body(first, team, tid)
    if p.is_gk or p.source != 'camera_foot':
        return
    foot, ball = xy(p), xy(first.ball)
    samples = []
    for i in range(a - 1, start, -1):
        f = world.frames[i]
        p = body(f, team, tid)
        if (i in blocked or contacts[i] not in (None, team) or f.control_track is not None
                or not p or p.source != 'camera_foot' or p.is_gk or not f.ball or f.ball.source != 'radar'):
            break
        pos, target = xy(p), xy(f.ball)
        gap = dist(pos, target)
        if gap > 2.25 or dist(foot, pos) > 1 + 12 / fps or dist(ball, target) > 1.25 + 14 / fps:
            break
        others = [dist(xy(q), target) for q in f.home_players + f.away_players if q.track_id != tid]
        if not f.home_players or not f.away_players or min(others, default=0) < gap + .75:
            break
        samples.append((i, pos, target, gap))
        foot, ball = pos, target
    if len(samples) < 3 or samples[0][0] - samples[-1][0] < .33 * fps:
        return
    _, end, finish, _ = samples[0]
    run, travel = dist(foot, end), dist(ball, finish)
    if min(run, travel) < 1.5:
        return
    cosine = sum((x-u)*(y-v) for x,u,y,v in zip(end, foot, finish, ball)) / (run * travel)
    if cosine < .8:
        return
    # Reject out-and-back paths even if the endpoints agree.
    for k, displacement in ((1, run), (2, travel)):
        length = sum(dist(x[k], y[k]) for x,y in zip(samples, samples[1:]))
        if length > displacement * 1.65 + .5:
            return
    return dict(first=samples[-1][0], last=samples[0][0], samples=len(samples),
                max_gap_m=round(max(s[3] for s in samples), 2), displacement_m=round(run, 2),
                player_source='camera_foot', ball_source='radar')


def attach_traces(review, world, ledger, players, detail):
    fps = ledger['fps']
    if (detail['match_id'] != ledger['match_id'] or detail['fps'] != fps
            or detail['offset'] != ledger['start'] or detail['model'] != ledger['model']
            or len(detail['contacts']) != len(world.frames)):
        raise ValueError('Different collection timeline')
    stationary = set(detail['stationary'])
    blocked = stationary | {v['sample'] for v in detail.get('flight_checks', [])}
    members = unique_members(players)
    for row in review['episodes']:
        row.pop('trace', None)
        j = row['prior_span']
        if j is None:
            continue
        before, after = ledger['spans'][j:j+2]
        start, stop = before['last'], after['first']
        if (before['team'] != row['previous_team'] or after['team'] != row['team']
                or not 0 < stop - start <= 3 * fps or any(
                    not world.frames[i].is_live or (i > start and i in world.cuts)
                    or i in stationary for i in range(start, stop + 1))):
            continue
        prior = endpoint(world, before, False, fps, members, blocked)
        collector = endpoint(world, after, True, fps, members, blocked)
        if not prior and not collector:
            continue
        lead = movement(world, start, collector, fps, detail['contacts'], blocked) if collector else None
        row['trace'] = dict(prior=prior, collector=collector, movement=lead, action_eligible=False)

