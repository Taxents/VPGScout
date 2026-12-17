"""Observed control sequences, independent of VPG box scores and kick classifications."""
from collections import Counter, defaultdict
from math import hypot
from statistics import median


def player_key(p):
    return p.username or f"{p.team}_{p.track_id}"


def candidate(frame, audit=None):
    def record(reason, player=None):
        if audit is not None:
            audit[reason] += 1
        return player
    ball = frame.ball
    if not frame.is_live:
        return record("inactive")
    if ball is None or ball.source == "rts_imputed":
        return record("no_observed_ball")
    if getattr(frame,'calibration_method',None)=='radar':
        holder = next((p for p in frame.home_players+frame.away_players
                       if p.track_id==frame.control_track and p.source != "rts_imputed"),None)
        return record("radar_contact" if holder else "radar_unresolved", holder)
    # When camera calibration drifts, the ball can still be located at a visible
    # pair of boots. Compare distances in player heights to account for zoom.
    if ball.px and ball.source in ("dfine","camera_ball","wasb_3frame"):
        px,py = ball.px
        feet = []
        for p in frame.home_players + frame.away_players:
            if p.cam_box and p.source in ("main_cam","fused_cam_radar"):
                l,t,r,b = p.cam_box
                d = hypot(px-(l+r)/2,py-b)/max(b-t,1)
                feet.append((d,p.track_id,p))
        feet.sort()
        # A visible, sustained ball at the feet is stronger than the estimated
        # shadow height. The motion fallback is vulnerable to white kit noise.
        if feet and feet[0][0] <= (.32 if ball.source=="wasb_3frame" else .52) and ball.speed_m_s <= 16:
            if len(feet)>1 and feet[1][0]-feet[0][0]<.16:
                return record("contested_feet")
            return record("camera_contact", feet[0][2])
    if ball.speed_m_s > 12 or ball.z_m > 1.4:
        return record("fast_or_high_ball")
    nearest = sorted((hypot(p.x_m-ball.x_m,p.y_m-ball.y_m),p.track_id,p)
                     for p in frame.home_players + frame.away_players if p.source != "rts_imputed")
    if not nearest or nearest[0][0] > 2.6:
        return record("outside_reach" if nearest else "no_observed_player")
    if len(nearest)>1 and nearest[1][0]-nearest[0][0] < .65:
        return record("contested_pitch")
    return record("pitch_contact", nearest[0][2])


def control_spells(frames, cuts, diagnostics=None):
    """Debounce duels. Require persistent control and no break in the live sequence."""
    decisions = Counter()
    retention = Counter()
    segment = 0
    streak = []
    spells = []
    last = None

    def finish():
        if not streak:
            return
        if len(streak)<2 or streak[-1][0].timestamp_s-streak[0][0].timestamp_s < .19:
            retention["too_short"] += len(streak)
            return
        retention["sustained"] += len(streak)
        f,p = streak[0]
        end,tail = streak[-1]
        if (spells and spells[-1]["segment"] == segment and spells[-1]["track"] == p.track_id
                and f.timestamp_s-spells[-1]["end_s"] <= .65):
            spells[-1].update(end_s=end.timestamp_s,end_xy=[tail.x_m,tail.y_m])
            return
        opponents = f.away_players if p.team == "HOME" else f.home_players
        pressure = min((hypot(q.x_m-p.x_m,q.y_m-p.y_m) for q in opponents if q.source != "rts_imputed"),default=None)
        spells.append(dict(segment=segment, track=p.track_id, team=p.team, player=player_key(p),
                           timestamp_s=f.timestamp_s, end_s=end.timestamp_s, start_xy=[p.x_m,p.y_m],
                           end_xy=[tail.x_m,tail.y_m], pressure_m=round(pressure,1) if pressure is not None else None,
                           evidence=f.ball.source, frame_idx=f.frame_idx))

    for f in frames:
        p = candidate(f, decisions)
        boundary = (not f.is_live or f.frame_idx in cuts or
                    (last is not None and f.timestamp_s-last.timestamp_s > .45))
        if last and last.ball and f.ball and hypot(f.ball.x_m-last.ball.x_m, f.ball.y_m-last.ball.y_m) > 3+42*(f.timestamp_s-last.timestamp_s):
            boundary = True
        if boundary or not p or (streak and streak[-1][1].track_id != p.track_id):
            finish()
            streak = []
        if boundary:
            segment += 1
        if p:
            streak.append((f,p))
        last = f
    finish()
    if diagnostics is not None:
        diagnostics.update(samples=dict(decisions), contacts=dict(retention), spells=len(spells))
    return spells


def enrich(frames, events, runs, players, home_right, cuts, offset, camera_changes=None):
    diagnostics = {}
    spells = control_spells(frames,cuts,diagnostics)
    per_player = defaultdict(Counter)
    dwell = defaultdict(list)
    types = defaultdict(Counter)
    links = defaultdict(Counter)
    changes = []
    prev = None
    last_loss = {}
    teams = {side:Counter() for side in ("HOME","AWAY")}
    for s in spells:
        name,side = s["player"],s["team"]
        stats = per_player[name]
        stats["controls"] += 1
        pressure = s["pressure_m"]
        if pressure is not None and pressure<=3.8:
            stats["pressured_controls"] += 1
        right = (side=="HOME") == home_right
        x,y = s["start_xy"]
        z = x if right else 105-x
        s["zone"] = "own third" if z < 35 else ("middle third" if z < 70 else "final third")
        s["vod_s"] = round(offset+s["timestamp_s"],2)
        stats["wide_controls"] += int(abs(y-34)>18)
        duration = s["end_s"]-s["timestamp_s"]
        dwell[name].append(duration)
        if duration >= .5 and hypot(s["end_xy"][0]-x, s["end_xy"][1]-y)>=4:
            stats["carries"] += 1
            s["carry_m"] = round(hypot(s["end_xy"][0]-x, s["end_xy"][1]-y),1)
            if (s["end_xy"][0]-x)*(1 if right else -1) >= 5:
                stats["progressive_carries"] += 1
        if prev and prev["segment"]==s["segment"] and s["timestamp_s"]-prev["end_s"] <= 1.8:
            gap = s["timestamp_s"]-prev["end_s"]
            travel = hypot(x-prev["end_xy"][0], y-prev["end_xy"][1])
            if camera_changes is None and travel <= 5+gap*40 and side != prev["team"]:
                loser = prev["player"]
                stats["possessions_won"] += 1
                per_player[loser]["possessions_lost"] += 1
                if prev["pressure_m"] is not None and prev["pressure_m"]<=3.8:
                    per_player[loser]["lost_after_pressure"] += 1
                teams[side]["regains"] += 1
                if z>52.5:
                    per_player[loser]["turnovers_own_half"] += 1
                if z>=70:
                    stats["high_regains"] += 1
                    teams[side]["high_regains"] += 1
                last_loss[prev["team"]] = (s["timestamp_s"],s["segment"])
                t,seg = last_loss.get(side,(-100,None))
                quick = s["segment"]==seg and s["timestamp_s"]-t<=5
                if quick:
                    stats["quick_regains"] += 1
                    teams[side]["quick_regains"] += 1
                changes.append(dict(timestamp_s=s["timestamp_s"],vod_s=s["vod_s"],team=side,
                    player_username=name, previous_player=loser, previous_team=prev["team"],
                    category="DEFENSIVE", action="POSSESSION_WON", phase="TRANSITION",
                    start_xy=s["start_xy"], zone=s["zone"], quick_regain=quick,
                    summary=f"Control changed from {loser} to {name} in the {s['zone']}."))
            elif travel >= 3 and travel <= 5+gap*40 and side == prev["team"] and name != prev["player"]:
                links[prev["player"]][name] += 1
        prev = s

    # Describe the outcome after a win, without assigning blame to the nearest defender.
    by_frame = {f.frame_idx:f for f in frames}
    spell_index = {s["timestamp_s"]:i for i,s in enumerate(spells)}
    for change in changes:
        index = spell_index[change["timestamp_s"]]
        spell = spells[index]
        f = by_frame[spell["frame_idx"]]
        defending = f.away_players if change["team"]=="HOME" else f.home_players
        defenders = [p for p in defending if not p.is_gk]
        x = change["start_xy"][0]
        right = (change["team"]=="HOME")==home_right
        change["outfield_observed"] = len(defenders)
        change["cover_observed"] = sum(p.x_m>x+3 if right else p.x_m<x-3 for p in defenders)
        # Only credit a follow-up when control remains with this side in the same live segment.
        for j in range(index+1,len(spells)):
            nxt = spells[j]
            dt = nxt["timestamp_s"]-change["timestamp_s"]
            if dt<=0:
                continue
            if dt>5 or nxt["segment"]!=spell["segment"] or nxt["team"]!=change["team"]:
                break
            if (nxt["start_xy"][0]-x)*(1 if right else -1)>=10:
                change["progressed_in_5s"] = True
                per_player[change["player_username"]]["regains_followed_by_progress"] += 1
                teams[change["team"]]["progressed"] += 1
                break
    if camera_changes is not None:
        changes=camera_changes
        for change in changes:
            teams[change['team']]['regains']+=1
            if change.get('zone')=='final third':teams[change['team']]['high_regains']+=1
    for r in runs:
        types[r.player_username][r.run_type] += 1
        teams[r.team]["runs"] += 1
    for e in events:
        if e.category not in ("PASS","KEY_PASS","LINE_BREAKING_PASS"):
            continue
        stats = per_player[e.player_username]
        t = teams[e.team]
        t["passes"] += 1
        t["unknown"] += int(e.outcome=="UNKNOWN")
        t["completed"] += int(e.outcome=="COMPLETE")
        t["under_pressure"] += int(e.under_pressure and e.outcome!="UNKNOWN")
        t["escaped_pressure"] += int(e.under_pressure and e.outcome=="COMPLETE")
        t["line_breaks"] += int(e.outcome=="COMPLETE" and e.defenders_bypassed>=2)
        t["switches"] += int(abs(e.end_xy[1]-e.start_xy[1])>=30 and e.outcome=="COMPLETE")
        stats["first_time_passes"] += int(e.is_first_time)
        stats["precision_indicators"] += int(e.precision_indicator!="NONE")
        stats["switches"] += int(abs(e.end_xy[1]-e.start_xy[1])>=30 and e.outcome=="COMPLETE")
        dx = (e.end_xy[0]-e.start_xy[0])*(1 if (e.team=="HOME")==home_right else -1)
        stats["progressive_passes"] += int(dx>=10 and e.outcome=="COMPLETE")
    for name,p in players.items():
        stats = per_player[name]
        for k in ("controls","possessions_won","possessions_lost","turnovers_own_half","high_regains",
                  "quick_regains","carries","progressive_carries","first_time_passes","precision_indicators",
                  "switches","progressive_passes","wide_controls","regains_followed_by_progress",
                  "pressured_controls","lost_after_pressure"):
            p[k] = stats[k]
        p["median_control_s"] = round(median(dwell[name]),2) if dwell[name] else None
        p["run_types"] = dict(types[name])
        p["next_control_by_teammate"] = dict(links[name])
        traits = []
        if p.get("unknown_pass_outcomes",0):
            traits.append(f"{p['unknown_pass_outcomes']} pass outcomes unseen")
        if p["passes"] >= 5:
            traits.append(f"{p['progressive_passes']}/{p['passes']} passes completed 10m+ forward")
            traits.append(f"{p['first_time_passes']} quick releases")
        if p["controls"] >= 4:
            traits.append(f"{p['wide_controls']}/{p['controls']} controls wide")
            traits.append(f"{p['progressive_carries']} forward carries")
        if p["pressured_controls"]>=3:
            traits.append(f"{p['lost_after_pressure']}/{p['pressured_controls']} lost after pressure")
        if types[name]:
            kind,count = types[name].most_common(1)[0]
            traits.append(f"{count} {kind.lower().replace('_',' ')}")
        p["tendencies"] = traits
    return dict(control_spells=spells,turnovers=changes,teams=teams,control_diagnostics=diagnostics)


def describe(review, home, away):
    lines = []
    for side,club in (("HOME",home),("AWAY",away)):
        t = review["teams"][side]
        lines.append(f"{club} · " + (f"{t['regains']} observed regains, {t['high_regains']} in the final third, "
            f"{t['quick_regains']} within 5s of losing control. {t['progressed']} led to 10m+ progress in 5s."
            if t['regains'] else "No sustained change of control detected. Regains unknown."))
        if t["passes"]:
            lines.append(f"{t['completed']}/{t['passes']-t['unknown']} passes with a visible outcome completed "
                         f"({t['unknown']} outcomes unseen). {t['line_breaks']} broke a line, {t['switches']} switched sides.")
        if t["under_pressure"]:
            lines.append(f"{t['escaped_pressure']}/{t['under_pressure']} completed under pressure.")
    return "\n".join(lines)
