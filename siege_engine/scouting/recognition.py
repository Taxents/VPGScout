"""Bind repeated, isolated overhead labels to measured bodies and fixture sides."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
import numpy as np

from siege_engine.tracking.ball import ground
from siege_engine.tracking.occlusions import in_panel, screened
from .attribution import Cue,tracklets


def _measured(track,obs,owners,groups,rejected,*,paired=False):
    """Return one isolated account and body per slot and exposure."""
    # Also called independently for conflict checks and archived observations.
    # A real radar position behind an overlay cannot authenticate its text.
    obs=screened(obs)
    boxes=getattr(obs,"image_panels",None)
    direct=track.direct
    supported=track.identity_supported
    live=track.live
    poses=track.pose()
    by_slot=defaultdict(set)
    by_user=defaultdict(set)
    candidates={}
    for hit in obs.reads:
        # Additional neighbours are a separate secondary sensor. They do
        # not train the controller palette, orientation or primary labels.
        if bool(hit.get("paired")) != paired:
            continue
        t,uid=hit["tick"],hit["uid"]
        if (uid not in owners or not 0<=t<len(track.pts) or not live[t]
                or hit.get("conflict") or not .80<=hit["q"]<=1.
                or not np.isfinite((hit["x"],hit["y"])).all()):
            continue
        if boxes is not None and in_panel(boxes[t],hit["x"],hit["y"]):
            rejected["image_panel"]+=1
            continue
        pose=poses[t]
        if not np.isfinite(pose).all() or pose[3]>1.45:
            rejected["camera"]+=1
            continue
        body=obs.bodies[t]
        dx=np.abs(body[:,0]-hit["x"])
        dy=body[:,1]-body[:,2]-hit["y"]
        rank=np.hypot(dx*1.35,np.minimum(abs(dy-19),abs(dy-35)))
        rank[(body[:,3]<.39)|(dx>13)|(dy<6)|(dy>44)]=np.inf
        a,b=np.argsort(rank)[:2]
        if rank[a]>13 or rank[a]+3>rank[b]:
            rejected["neighbour"]+=1
            continue
        xy=ground(body[a,:2],pose)
        dist=np.linalg.norm(track.xy[t,:22]-xy,axis=1)
        dist[~supported[t,:22]]=np.inf
        j,k=np.argsort(dist)[:2]
        if (not direct[t,j] or dist[j]>1.85 or dist[j]+.90>dist[k] or groups[t,j]<0):
            rejected["pitch"]+=1
            continue
        j=int(j)
        verified=hit.get("kind") in ("handle","lobby")
        strength=round(float(hit["q"])*(.98 if verified else .94),4)
        cue=Cue(j,uid,t,hit.get("kind","text"),strength,verified,between_labels=not verified)
        by_slot[t,j].add(uid)
        by_user[t,uid].add(j)
        key=t,j,uid
        prev=candidates.get(key)
        if prev is None or (cue.direct,cue.strength)>(prev[0].direct,prev[0].strength):
            candidates[key]=cue,int(a),hit
    for (t,j,uid),item in candidates.items():
        if len(by_slot[t,j])!=1 or len(by_user[t,uid])!=1:
            rejected["competing_name"]+=1
            continue
        yield item


def _score_sides(track,meta,ctx):
    """Cross-check team direction with measured attacks and confirmed score changes.

    The footage can name the scoring club without naming a player. A change
    which aligns with both directions cannot corroborate either one.
    """
    board=meta.get("board",{})
    if (not all(board.get(key) for key in ("qualified","teams_match","score_matches","verified"))
            or board.get("clock_reset") or
            board.get("observed_score")!="-".join(map(str,ctx["score"]))):
        return [0,0]
    score=[0,0]
    last=-1
    for change in board.get("changes",[]):
        team=change.get("team")
        stamp=change.get("timestamp_s")
        if (team not in ("HOME","AWAY") or not isinstance(stamp,(int,float))
                or not last<stamp<len(track.pts)/6):
            return [0,0]
        score[int(team=="AWAY")]+=1
        if change.get("score")!="-".join(map(str,score)):
            return [0,0]
        last=stamp
    if score!=list(ctx["score"]) or not sum(score):
        return [0,0]
    from siege_engine.vision.board import finishes
    view=replace(track,meta={**track.meta,"board":board})
    reliable=track.direct[:,22]&~track.blocked&((track.disputes&(1<<22))==0)
    checks=[{f["read"] for f in finishes(view,i)
             if reliable[f["at"]-4:f["at"]+1].all()} for i in (0,1)]
    return [len(checks[i]-checks[1-i]) for i in (0,1)]


def _separated(ticks,minimum_gap=180):
    """Count independent half-minute windows, avoiding bucket-edge duplicates."""
    last=-minimum_gap
    count=0
    for t in sorted(ticks):
        if t>=last+minimum_gap:
            last=t
            count+=1
    return count


def _orientation(episodes,owners,score_sides,shirt_sides=None,*,aux=None):
    # One long spell cannot identify the broadcast team by itself. A side
    # vote and the right to name an individual action have separate proofs.
    from .orientation import resolve_orientation_5way
    ballots=[set(),set()]
    groups_by_user=defaultdict(list)
    side_reads=defaultdict(lambda:[set(),set()])
    for (uid,_),reads in episodes.items():
        cues=sorted(reads.values(),key=lambda c:c.tick)
        orientation=owners[uid]^(cues[0].slot//11)
        side_reads[uid][orientation].update(reads)
        if sum(q.direct for q in cues)<2 and sum(not q.direct for q in cues)<3:
            continue
        ballots[orientation].add(uid)
        groups_by_user[uid].append((orientation,cues))
    # Shirt labels can be visible on separate camera shots without surviving
    # a single long tracklet. Reuse that evidence for the TEAM ONLY when two
    # independently measured scoring attacks supply the same direction.
    # Nobody acquires a named tracklet by stitching single observations.
    cross=[set(),set()]
    for side in (0,1):
        if score_sides[side]<2 or score_sides[1-side]:
            continue
        for uid,reads in side_reads.items():
            if (not reads[1-side] and len(reads[side])>=5 and
                    _separated(reads[side])>=3 and uid not in ballots[side]):
                ballots[side].add(uid)
                cross[side].add(uid)
    # A fixture can finish 0-0. The fallback needs an isolated raw radar
    # peak, a direct player, and independently fitted shirt colours on each
    # of at least five time points. Contradictions never become votes.
    kits=[set(),set()]
    for uid,reads in (shirt_sides or {}).items():
        for team in (0,1):
            side=owners[uid]^team
            if (uid in ballots[side] or reads[1-team] or len(reads[team])<5
                    or _separated(reads[team])<3 or score_sides[1-side]
                    or len(side_reads[uid][1-side])>1):
                continue
            ballots[side].add(uid)
            kits[side].add(uid)
    conflicts=ballots[0]&ballots[1]
    ballots=[b-conflicts for b in ballots]
    lead=int(len(ballots[1])>len(ballots[0]))
    votes=[len(b) for b in ballots]
    present={owners[k] for k in ballots[lead]}
    aux=aux or {}
    decision=resolve_orientation_5way(
        votes=votes,
        conflicts=len(conflicts),
        present_teams=len(present),
        score_sides=score_sides,
        swatch_vote=aux.get("swatch_vote"),
        streamer_vote=aux.get("streamer_vote"),
        lobby_vote=aux.get("lobby_vote"),
    )
    winner=decision.winner
    cues=[]
    if winner is not None:
        for uid in sorted(ballots[winner]):
            for side,group in groups_by_user[uid]:
                if side==winner:
                    cues.extend(group)
    return winner,cues,dict(votes=votes,conflicts=len(conflicts),
                            separated_votes=[len(b) for b in cross],score_sides=score_sides,
                            shirt_votes=[len(b) for b in kits],orientation_basis=decision.basis)


def bind(track,obs,ctx,*,shoulder_markers=False):
    track=track.analysis_view()
    # Use the same unobscured camera feet and pointers for colour calibration,
    # side votes, adjacent labels and any controller-derived identity.
    obs=screened(obs)
    owners={p[0]:ctx["teams"].index(p[2]) for p in ctx["roster"]}
    groups=tracklets(track)
    rejected=Counter()
    episodes=defaultdict(dict)
    matches=list(_measured(track,obs,owners,groups,rejected))
    for cue,_,_ in matches:
        episodes[cue.uid,groups[cue.tick,cue.slot]][cue.tick]=cue
    keepers={p[0] for p in ctx["roster"] if len(p)>4 and p[4]=="GK"}
    score_sides=_score_sides(track,obs.meta,ctx)
    aux={}
    if "swatch_vote" in obs.meta:
        aux["swatch_vote"]=obs.meta.get("swatch_vote")
    elif obs.meta.get("scoreboard_swatches_bgr") and obs.meta.get("radar_team_bgr"):
        from .orientation import swatch_orientation
        sv,_=swatch_orientation(obs.meta["scoreboard_swatches_bgr"],obs.meta["radar_team_bgr"])
        if sv is not None:
            aux["swatch_vote"]=sv
    if obs.meta.get("streamer_vote") in (0,1):
        aux["streamer_vote"]=int(obs.meta["streamer_vote"])
    lobby_v = obs.meta.get("lobby_vote")
    if lobby_v is None:
        lobby_v = obs.meta.get("lobby_side")
    if lobby_v in (0, 1):
        aux["lobby_vote"] = int(lobby_v)
    winner,cues,audit=_orientation(episodes,owners,score_sides,aux=aux)
    if winner is None and len(matches)>=5:
        from .side_evidence import shirt_sides
        kits=shirt_sides(track,obs,matches,keepers,groups=groups)
        winner,cues,audit=_orientation(episodes,owners,score_sides,kits,aux=aux)
    audit["text_bound"]=len(cues)
    if winner is not None and audit["votes"][winner]-1>=max(2,4*audit["votes"][1-winner]):
        from .controller import extend
        extra,checks=extend(track,obs,groups,matches,owners,winner,keepers)
        cues.extend(extra)
        audit["controllers"]=checks
        if any(hit.get("paired") for hit in obs.reads):
            from .paired_labels import recover
            secondary=list(_measured(track,obs,owners,groups,rejected,paired=True))
            extra,checks=recover(track,obs,groups,matches,secondary,cues,owners,winner,keepers)
            cues.extend(extra)
            audit["recapture"]=checks
        if shoulder_markers:
            # Research control. Secondary, per-exposure evidence cannot take
            # part in orientation voting, controller calibration or pairing.
            from .shoulder import extend as shoulders
            extra,checks=shoulders(track,obs,groups,matches,cues,owners,winner,keepers)
            cues.extend(extra)
            audit["shoulders"]=checks
    if winner is not None:
        # Dedicated 3-class box-anchored GK binding via Bayesian Identity Graph:
        # binds the modal deepest box occupant to the unique VPG GK without outfield kit vetoes.
        try:
            from .attribution import directions
            from .identity_graph import TrackletNode, solve_identity_graph
            dir_vec = directions(track)
            gk_added = 0
            for team_idx in (0, 1):
                side_slot = team_idx ^ winner
                roster_side = [
                    (int(p[0]), str(p[4]))
                    for p in ctx["roster"]
                    if ctx["teams"].index(p[2]) == team_idx
                ]
                gk_uids = [u for u, r in roster_side if r.upper() == "GK"]
                if len(gk_uids) != 1:
                    continue
                slots = np.arange(side_slot * 11, (side_slot + 1) * 11)
                sign = dir_vec * (1 - 2 * side_slot)
                valid_t = np.flatnonzero(track.live & (sign != 0))
                if len(valid_t) < 20:
                    continue
                px = np.where(
                    sign[valid_t, None] > 0,
                    track.xy[valid_t][:, slots, 0],
                    105.0 - track.xy[valid_t][:, slots, 0],
                )
                sup = track.identity_supported[valid_t][:, slots]
                deep_col = np.where(sup, px, 999.0).argmin(axis=1)
                gk_col = int(np.bincount(deep_col, minlength=11).argmax())
                gk_slot = int(slots[gk_col])
                gk_ticks = valid_t[sup[:, gk_col] & (px[:, gk_col] <= 18.0)]
                if len(gk_ticks) >= 15:
                    nodes = [TrackletNode(0, side_slot, gk_slot, int(gk_ticks[0]), int(gk_ticks[-1]), (0.04, 0.50), is_gk_box=True)]
                    solved = solve_identity_graph(nodes, roster_side)
                    if 0 in solved and solved[0].vpg_user_id > 0:
                        gk_uid = solved[0].vpg_user_id
                        for t_g in gk_ticks[::6]:
                            cues.append(Cue(gk_slot, gk_uid, int(t_g), "gk_box_unique", 0.96, True))
                            gk_added += 1
            if gk_added:
                audit["gk_graph_cues"] = gk_added
        except Exception:
            pass
        # Closed-World 11v11 Global Identity Solver: fuse accumulated OCR reads, bottom-corner HUD,
        # lobby locks, 90-minute spatial formation centroids, unique-role locks, and VPG goal-scorer Sudoku
        # so identified players persist across the full 90 minutes (Tier-2 with direct-conflict veto).
        try:
            from .attribution import directions
            from .global_identity import solve_team_global_identity
            from .goal_oracle import detect_scoreboard_goals
            dir_vec = directions(track)
            # Solve per continuous play segment (between track.boundaries) so radar slot
            # scrambling across camera cuts never averages out player formation positions!
            seg_ids = np.cumsum(track.boundaries, dtype=np.int32)
            # Group OCR & HUD votes by (seg_id, slot, uid)
            seg_ocr = defaultdict(lambda: defaultdict(float))
            for cue, _, _ in matches:
                if owners.get(cue.uid) == ((cue.slot // 11) ^ winner):
                    seg_ocr[int(seg_ids[cue.tick])][(cue.slot, cue.uid)] += float(cue.strength)
            seg_hud = defaultdict(lambda: defaultdict(float))
            creads = obs.meta.get("corner_hud_reads") or []
            if creads:
                from siege_engine.vision.corner_hud import match_lexicon
                extra_handles = ctx.get("handles") or {}
                lex = {}
                for p in ctx["roster"]:
                    if p[0] and p[1]:
                        uid_i = int(p[0])
                        aliases_u = [str(p[1])]
                        aliases_u.extend(extra_handles.get(uid_i, ()))
                        lex[uid_i] = list(dict.fromkeys(a for a in aliases_u if a))
                for tk, _corner, txt, conf in creads:
                    if not (0 <= tk < len(track.live)) or not track.live[tk]:
                        continue
                    uid_m, lconf = match_lexicon(txt, lex)
                    if uid_m is None or uid_m not in owners:
                        continue
                    bxy = track.xy[tk, 22, :]
                    if not np.isfinite(bxy).all():
                        continue
                    side_slot_m = owners[uid_m] ^ winner
                    cand_slots = np.arange(side_slot_m * 11, (side_slot_m + 1) * 11)
                    pxy = track.xy[tk, cand_slots, :]
                    ok_p = np.isfinite(pxy[:, 0]) & np.isfinite(pxy[:, 1])
                    if not ok_p.any():
                        continue
                    dists = np.where(ok_p, np.linalg.norm(pxy - bxy[None, :], axis=1), 999.0)
                    best_k = int(np.argmin(dists))
                    if dists[best_k] <= 3.5:
                        seg_hud[int(seg_ids[tk])][(int(cand_slots[best_k]), int(uid_m))] += float(conf * lconf)
            seg_goals = defaultdict(lambda: defaultdict(lambda: {"goals": 0}))
            try:
                for g in detect_scoreboard_goals(track, winner, []):
                    sh_sl = g.get("shooter_slot")
                    if sh_sl is not None and 0 <= g["start"] < len(seg_ids):
                        seg_goals[int(seg_ids[g["start"]])][int(sh_sl)]["goals"] += 1
            except Exception:
                pass
            lobby_locks = obs.meta.get("lobby_slot_locks") or {}
            lobby_side = obs.meta.get("lobby_side")
            lobby_role_locks = obs.meta.get("lobby_role_locks") or {}
            lobby_sides_map = obs.meta.get("lobby_sides_map") or {}
            # Build per-team uid -> (exact_lobby_role, match_mode) for BOTH teams when dual-POV lobbies exist!
            team_lobby_roles: dict[int, dict[int, tuple[str, str]]] = {0: {}, 1: {}}
            if lobby_sides_map:
                for sk, rmap in lobby_sides_map.items():
                    t_idx = int(sk)
                    if t_idx in (0, 1) and isinstance(rmap, dict):
                        for lrole, pair in rmap.items():
                            if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                                team_lobby_roles[t_idx][int(pair[0])] = (str(lrole).upper(), str(pair[1]))
            elif lobby_side in (0, 1):
                for lrole, pair in lobby_role_locks.items():
                    if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                        team_lobby_roles[int(lobby_side)][int(pair[0])] = (str(lrole).upper(), str(pair[1]))
            bounds = np.flatnonzero(track.boundaries)
            seg_edges = list(zip(bounds.tolist(), list(bounds[1:].tolist()) + [len(track.live)]))
            global_added = 0
            seg_slot_bindings = {}
            seg_slot_tick = {}
            for a, b in seg_edges:
                if b - a < 6 or not track.live[a:b].any():
                    continue
                sid = int(seg_ids[a])
                for team_idx in (0, 1):
                    side_slot = team_idx ^ winner
                    slots = list(range(side_slot * 11, (side_slot + 1) * 11))
                    sign = dir_vec[a:b] * (1 - 2 * side_slot)
                    rel_valid = np.flatnonzero(track.live[a:b] & (sign != 0))
                    if len(rel_valid) < 5:
                        continue
                    valid_t = a + rel_valid
                    centroids = {}
                    for sl in slots:
                        t_sl = valid_t[track.identity_supported[valid_t, sl]]
                        if len(t_sl) < 4:
                            continue
                        s_sl = dir_vec[t_sl] * (1 - 2 * side_slot)
                        px = np.where(s_sl > 0, track.xy[t_sl, sl, 0], 105.0 - track.xy[t_sl, sl, 0])
                        py = np.where(s_sl > 0, track.xy[t_sl, sl, 1], 68.0 - track.xy[t_sl, sl, 1])
                        centroids[sl] = (float(np.nanmedian(px)) / 105.0, float(np.nanmedian(py)) / 68.0)
                        seg_slot_tick[sid, sl] = int(t_sl[0])
                    if len(centroids) < 6:
                        continue
                    ea_map = ctx.get("ea_stats") or {}
                    roster_team = []
                    for p in ctx["roster"]:
                        if ctx["teams"].index(p[2]) != team_idx:
                            continue
                        uid_p = int(p[0])
                        role_p = str(p[4]) if len(p) > 4 else ""
                        lobby_mode = None
                        if uid_p in team_lobby_roles[team_idx]:
                            role_p, lobby_mode = team_lobby_roles[team_idx][uid_p]
                        es = ea_map.get(uid_p) or {}
                        roster_team.append(
                            {
                                "uid": uid_p,
                                "role": role_p,
                                "lobby_mode": lobby_mode,
                                "goals": max(int(p[7] or 0) if len(p) > 7 else 0, int(es.get("goals") or 0)),
                                "shots": max(int(p[9] or 0) if len(p) > 9 else 0, int(es.get("shots") or 0)),
                                "passes": int(es.get("passes") or 0),
                                "saves": max(int(p[11] or 0) if len(p) > 11 else 0, int(es.get("saves") or 0)),
                            }
                        )
                    bindings = solve_team_global_identity(
                        slots=[sl for sl in slots if sl in centroids],
                        slot_centroids=centroids,
                        roster=roster_team,
                        lobby_locks=lobby_locks,
                        hud_votes=dict(seg_hud[sid]),
                        ocr_votes=dict(seg_ocr[sid]),
                        slot_stats=dict(seg_goals[sid]),
                        min_margin=1.2,
                        allow_spatial_only=False,
                    )
                    for sl, bnd in bindings.items():
                        if bnd.role == "GK":
                            continue
                        seg_slot_bindings[sid, sl] = (bnd.vpg_user_id, bnd.confidence)
            # Propagate verified segment-slot bindings across short micro-cuts (<= 3.0s)
            # AND across long cuts (replays/halftime) via attacking-right topology + 64-d Re-ID
            if seg_slot_bindings:
                from siege_engine.tracking.track_stitcher import propagate_segment_bindings, propagate_across_long_cuts
                propagated = propagate_segment_bindings(track, seg_edges, seg_ids, seg_slot_bindings)
                propagated = propagate_across_long_cuts(track, seg_edges, seg_ids, dir_vec, propagated)
                seg_first_tick = {int(seg_ids[a]): a for a, b in seg_edges if b > a and track.live[a:b].any()}
                for (sid, sl), (uid_b, conf_b) in propagated.items():
                    tk_b = seg_slot_tick.get((sid, sl), seg_first_tick.get(sid))
                    if tk_b is not None:
                        cues.append(Cue(sl, uid_b, int(tk_b), "global_ilp", conf_b, False))
                        global_added += 1
                if len(propagated) > len(seg_slot_bindings):
                    audit["stitched_seg_slots"] = len(propagated) - len(seg_slot_bindings)
            if global_added:
                audit["global_ilp_seg_slots"] = global_added
        except Exception as exc:
            audit["global_ilp_error"] = f"{type(exc).__name__}: {exc}"
    audit.update(bound=len(cues),labels=len(obs.reads),rejected=dict(rejected))
    return winner,cues,audit


def gate(track,ctx,orientation,meta):
    """Apply the existing full-clock, direct-evidence and stability floors."""
    issues=[]
    board=meta.get("board",{})
    anchors=board.get("anchors",[])
    if not board.get("qualified") or board.get("clock_reset") or board.get("observed_score")!="-".join(
            str(v) for v in ctx["score"]):
        issues.append("Unconfirmed fixture, clock or final score")
    periods=[set() for _ in range(6)]
    for _,sec in anchors:
        if 0<=sec<5400:
            periods[sec//900].add(sec)
    if len(anchors)<60 or anchors[0][1]>120 or anchors[-1][1]<5400 or min(map(len,periods))<2:
        issues.append("Incomplete match clock")
    if orientation not in (0,1):
        issues.append("Participant sides unresolved")
    full=track
    track=full.analysis_view()
    report=track.summary()
    live=report["live"]
    direct=track.direct[track.live]
    if live<3600 or report["supported"]*5<live*3:
        issues.append("Insufficient simultaneous support")
    if direct[:,:22].sum()*10<live*22*5 or direct[:,22].sum()*2<live:
        issues.append("Too few direct measurements")
    # Restoring pre-recovery support cannot erase a physical jump in
    # the complete replay. Either view can veto a discontinuity.
    replay=report if full is track else full.summary()
    if report["player_jumps"] or report["ball_jumps"] or replay["player_jumps"] or replay["ball_jumps"]:
        issues.append("Motion discontinuity")
    if len(track.meta.get("absent_pts",()))>.01*len(track.pts):
        issues.append("Source timing gaps")
    return issues
