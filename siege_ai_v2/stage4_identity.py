"""Stage 4: 5-Signal Roster-Constrained 22-Player Identity & Relative Formation Role Solver.

Fuses:
  1. Exact VPG Match Lineup Prior (when match_id known) -> fallback Signed Club Contracts
  2. Dual-Roster Orientation-Safe Bottom HUD Nameplate OCR (auto-detects Home vs Away POV HUD sides!)
  3. Overhead Pro Clubs Gamertag OCR (optional sparse check)
  4. Online DINOv2-Small Custom-Pro Visual Gallery (propagates confirmed HUD IDs off-ball across cuts!)
  5. Relative Rank-Normalized Team Formation & Flank Assignment (immune to high-press vs low-block shifts!)
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import re
import sqlite3
import cv2
import numpy as np
from rapidfuzz import fuzz, process
from scipy.optimize import linear_sum_assignment

from .config import DEFAULT_DB_PATH, PITCH_LENGTH_M, PITCH_WIDTH_M, ROIS
from .stage3_tracker import TrackedWorldFrame


@dataclass
class RosterPlayer:
    username: str
    pos_group: str   # "GK" | "CB" | "WB" | "CDM" | "CM" | "CAM" | "ST"
    exact_pos: str   # e.g. "LCB", "CCB", "RCB", "LWB", "RWB", "CDM", "LCM", "RCM", "CAM", "ST"
    flank: str       # "L" | "C" | "R" | "ANY"
    vpg_index: float
    vpg_user_id: int = 0


def _normalize_pos(raw_pos: str) -> Tuple[str, str, str]:
    """Map any VPG position string into (pos_group, exact_pos, flank)."""
    p = str(raw_pos or "CM").strip().upper()
    flank = "ANY"
    if p.startswith("L") and p not in ("LM",):
        flank = "L"
    elif p.startswith("R") and p not in ("RM",):
        flank = "R"
    elif p in ("LM", "LW", "LWB", "LB", "LF", "LAM", "LCB", "LCM", "LDM", "LST"):
        flank = "L"
    elif p in ("RM", "RW", "RWB", "RB", "RF", "RAM", "RCB", "RCM", "RDM", "RST"):
        flank = "R"
    elif p in ("GK", "CCB", "CDM", "CAM", "CF"):
        flank = "C"

    if p == "GK":
        return "GK", "GK", "C"
    if p in ("CB", "LCB", "CCB", "RCB", "DEF", "SW"):
        return "CB", p if p in ("LCB", "CCB", "RCB") else "CB", flank
    if p in ("WB", "LWB", "RWB", "LB", "RB", "FB", "LM", "RM", "WM"):
        return "WB", p, flank
    if p in ("CDM", "LDM", "RDM", "DM"):
        return "CDM", "CDM", flank
    if p in ("CM", "LCM", "RCM", "MID"):
        return "CM", p if p in ("LCM", "RCM") else "CM", flank
    if p in ("CAM", "LAM", "RAM", "AM"):
        return "CAM", p if p in ("LAM", "RAM") else "CAM", flank
    if p in ("ST", "LST", "RST", "CF", "LW", "RW", "LF", "RF", "ATT", "FWD"):
        return "ST", p, flank
    return "CM", "CM", "ANY"


def load_match_lineup_prior(
    db_path: Path,
    match_id: Optional[int],
    home_team: str,
    away_team: str,
) -> Tuple[List[RosterPlayer], List[RosterPlayer]]:
    """Load exact 11v11 lineup from player_matches when match_id is known, else fall back to signed club rosters."""
    home_out: List[RosterPlayer] = []
    away_out: List[RosterPlayer] = []
    if match_id and db_path.exists():
        try:
            conn = sqlite3.connect(str(db_path))
            cur = conn.cursor()
            rows = cur.execute(
                """SELECT username,team_name,position,65.0,vpg_user_id FROM player_matches
                    WHERE match_id=? AND vpg_user_id>0 AND is_forfeit=0""",
                (int(match_id),),
            ).fetchall()
            conn.close()
            for u, tname, pos, idx, uid in rows:
                if not u:
                    continue
                pg, ep, fl = _normalize_pos(pos)
                rp = RosterPlayer(str(u), pg, ep, fl, float(idx or 65.0), int(uid))
                tl = str(tname or "").lower()
                if tl == home_team.lower():
                    home_out.append(rp)
                elif tl == away_team.lower():
                    away_out.append(rp)
        except Exception:
            pass
    if match_id:
        return home_out, away_out
    if len(home_out) < 6:
        home_out = load_club_roster_prior(db_path, home_team)
    if len(away_out) < 6:
        away_out = load_club_roster_prior(db_path, away_team)
    return home_out, away_out


def load_club_roster_prior(db_path: Path, club_name: str) -> List[RosterPlayer]:
    """Load currently signed players (club_contracts -> fallback player_ratings) for constrained identity binding."""
    if not club_name or not db_path.exists():
        return []
    out: List[RosterPlayer] = []
    seen = set()
    try:
        conn = sqlite3.connect(str(db_path))
        cur = conn.cursor()
        try:
            rows = cur.execute(
                """SELECT c.username, COALESCE(p.primary_pos, c.position, 'CM'), COALESCE(p.vpg_index, 60.0)
                   FROM club_contracts c
                   LEFT JOIN player_ratings p ON LOWER(p.username)=LOWER(c.username)
                   WHERE c.status='active' AND (LOWER(c.team_name)=LOWER(?) OR LOWER(c.team_slug)=LOWER(?))
                   ORDER BY COALESCE(p.vpg_index, 0) DESC""",
                (club_name, club_name.replace(" ", "-")),
            ).fetchall()
        except Exception:
            rows = []
        if not rows:
            rows = cur.execute(
                """SELECT username, COALESCE(primary_pos, 'CM'), COALESCE(vpg_index, 60.0)
                   FROM player_ratings
                   WHERE LOWER(current_club)=LOWER(?) OR LOWER(current_club_slug)=LOWER(?)
                   ORDER BY vpg_index DESC LIMIT 28""",
                (club_name, club_name.replace(" ", "-")),
            ).fetchall()
        conn.close()
        for u, pos, idx in rows:
            if u and u.lower() not in seen:
                seen.add(u.lower())
                pg, ep, fl = _normalize_pos(pos)
                out.append(RosterPlayer(str(u), pg, ep, fl, float(idx or 60.0)))
    except Exception:
        pass
    return out


# RELATIVE rank-normalized depth targets (0.0 = deepest outfield defender, 1.0 = highest striker!)
# Completely invariant to high-press vs low-block team positioning!
REL_DEPTH_ANCHORS = {
    "GK": -0.25,
    "CB": 0.08,
    "CDM": 0.34,
    "WB": 0.44,
    "CM": 0.56,
    "CAM": 0.74,
    "ST": 0.94,
}


def _clean_ocr_text(raw: str) -> str:
    txt = re.sub(r"[^A-Za-z0-9_\- ]+", "", raw).strip()
    if len(txt) < 3 or len(txt) > 22:
        return ""
    low = txt.lower()
    if low in {"pass", "shoot", "lob", "sprint", "jockey", "tackle", "siege", "fifa", "fc27"} or low.isdigit():
        return ""
    return txt


def _match_roster_name(raw: str, roster_names: List[str]) -> Tuple[str, float]:
    clean = _clean_ocr_text(raw)
    if not clean:
        return "", 0.0
    if not roster_names:
        return clean, 0.55
    clean = re.sub(r"^\d{1,2} | \d{1,2}$", "", clean)
    # Shirt numbers often adjoin the handle. Only strip when it yields a unique exact match.
    exact = [u for u in roster_names if re.fullmatch(r"(?:\d{1,2})?" + re.escape(u) + r"(?:\d{1,2})?",clean,re.I)]
    if len(exact)==1:
        return exact[0],1.
    best = process.extractOne(clean, roster_names, scorer=fuzz.ratio, processor=str.casefold)
    if best and best[1] >= 72.0:
        return str(best[0]), float(best[1]) / 100.0
    return "", 0.0


def _infer_tactical_role_labels(
    outfield_coords: Dict[int, Tuple[float, float]],
) -> Dict[int, Tuple[str, str, float, float]]:
    """Assign exact formation-relative tactical roles (LCB/CCB/RCB/LWB/RWB/CDM/LCM/RCM/CAM/LST/RST) to 10 outfield tracks.

    Input: track_id -> (att_x in [0,1], att_y in [0,1] where y=0 is LEFT touchline in attacking direction).
    Returns: track_id -> (pos_group, role_label, rel_x, att_y).
    """
    if not outfield_coords:
        return {}
    xs = [v[0] for v in outfield_coords.values()]
    min_x, max_x = min(xs), max(xs)
    span_x = max(max_x - min_x, 0.16)

    rel_map = {tid: ((ax - min_x) / span_x, ay) for tid, (ax, ay) in outfield_coords.items()}
    tids_by_depth = sorted(rel_map.keys(), key=lambda t: rel_map[t][0])

    # Identify deepest line (CBs: 2 or 3 central defenders, or 2 CBs + 2 FBs if wide)
    roles: Dict[int, Tuple[str, str, float, float]] = {}
    remaining = set(tids_by_depth)

    # 1. Strikers / Forwards: highest 1-2 central/front players (rel_x >= 0.78)
    front = [t for t in tids_by_depth if rel_map[t][0] >= 0.78]
    if not front and tids_by_depth:
        front = [tids_by_depth[-1]]
    front = sorted(front, key=lambda t: rel_map[t][1])
    if len(front) == 1:
        t = front[0]
        roles[t] = ("ST", "ST", rel_map[t][0], rel_map[t][1])
        remaining.discard(t)
    elif len(front) == 2:
        for t, lbl in zip(front, ("LST", "RST")):
            roles[t] = ("ST", lbl, rel_map[t][0], rel_map[t][1])
            remaining.discard(t)
    else:
        # 3 front players: LW / ST / RW
        for idx, t in enumerate(front[:3]):
            lbl = "LW" if idx == 0 else ("RW" if idx == 2 else "ST")
            roles[t] = ("ST", lbl, rel_map[t][0], rel_map[t][1])
            remaining.discard(t)

    # 2. Wide Wingbacks / Fullbacks / Wide Mids: extreme touchline runners (att_y <= 0.24 or att_y >= 0.76)
    wide_left = sorted([t for t in remaining if rel_map[t][1] <= 0.26], key=lambda t: rel_map[t][1])
    wide_right = sorted([t for t in remaining if rel_map[t][1] >= 0.74], key=lambda t: -rel_map[t][1])
    if wide_left:
        t = wide_left[0]
        lbl = "LB" if rel_map[t][0] < 0.28 else "LWB"
        roles[t] = ("WB", lbl, rel_map[t][0], rel_map[t][1])
        remaining.discard(t)
    if wide_right:
        t = wide_right[0]
        lbl = "RB" if rel_map[t][0] < 0.28 else "RWB"
        roles[t] = ("WB", lbl, rel_map[t][0], rel_map[t][1])
        remaining.discard(t)

    # 3. Center Backs: deepest 2-3 remaining central players (rel_x <= 0.30)
    rem_depth = sorted(remaining, key=lambda t: rel_map[t][0])
    cbs = [t for t in rem_depth if rel_map[t][0] <= 0.30][:3]
    if len(cbs) < 2 and len(rem_depth) >= 2:
        cbs = rem_depth[:2]
    cbs = sorted(cbs, key=lambda t: rel_map[t][1])
    if len(cbs) == 3:
        for t, lbl in zip(cbs, ("LCB", "CCB", "RCB")):
            roles[t] = ("CB", lbl, rel_map[t][0], rel_map[t][1])
            remaining.discard(t)
    elif len(cbs) == 2:
        for t, lbl in zip(cbs, ("LCB", "RCB")):
            roles[t] = ("CB", lbl, rel_map[t][0], rel_map[t][1])
            remaining.discard(t)
    elif len(cbs) == 1:
        t = cbs[0]
        roles[t] = ("CB", "CB", rel_map[t][0], rel_map[t][1])
        remaining.discard(t)

    # 4. Midfielders (CDM / CM / CAM) sorted by depth
    mids = sorted(remaining, key=lambda t: rel_map[t][0])
    if len(mids) >= 1 and rel_map[mids[0]][0] <= 0.50:
        t = mids.pop(0)
        roles[t] = ("CDM", "CDM", rel_map[t][0], rel_map[t][1])
    if len(mids) >= 1 and rel_map[mids[-1]][0] >= 0.62:
        t = mids.pop(-1)
        roles[t] = ("CAM", "CAM", rel_map[t][0], rel_map[t][1])
    # Remaining midfielders ordered left-to-right
    mids = sorted(mids, key=lambda t: rel_map[t][1])
    for idx, t in enumerate(mids):
        if len(mids) == 2:
            lbl = "LCM" if idx == 0 else "RCM"
        elif rel_map[t][1] < 0.38:
            lbl = "LCM"
        elif rel_map[t][1] > 0.62:
            lbl = "RCM"
        else:
            lbl = "CM"
        roles[t] = ("CM", lbl, rel_map[t][0], rel_map[t][1])

    return roles


class RosterIdentitySolver:
    """5-signal identity & relative-formation role solver binding track_ids to exact VPG usernames."""

    def __init__(
        self,
        home_team: str,
        away_team: str,
        db_path: Path = DEFAULT_DB_PATH,
        home_attacks_right: bool = True,
        match_id: Optional[int] = None,
    ):
        self.home_team = home_team
        self.away_team = away_team
        self.home_attacks_right = home_attacks_right
        self.match_id = match_id
        self.home_roster, self.away_roster = load_match_lineup_prior(db_path, match_id, home_team, away_team)
        self.home_names = [r.username for r in self.home_roster]
        self.away_names = [r.username for r in self.away_roster]
        try:
            from rapidocr_onnxruntime import RapidOCR
            self.ocr = RapidOCR(use_angle_cls=False, intra_op_num_threads=2, inter_op_num_threads=1)
        except Exception:
            try:
                from rapidocr_onnxruntime import RapidOCR
                self.ocr = RapidOCR()
            except Exception:
                self.ocr = None

        self.direct = defaultdict(Counter)
        self.overhead = defaultdict(Counter)
        self.hud_votes = []
        self.evidence = defaultdict(set)
        self.votes: Dict[int, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self.pro_gallery: Dict[str, List[np.ndarray]] = defaultdict(list)
        self.hud_samples: Dict[int, Tuple[str, str]] = {}
        self._raw_hud_obs: List[Tuple[int, str, str]] = []  # (frame_idx, left_raw, right_raw)

    def _read_hud_names(self, frame):
        # The two plates are fixed single text lines. Bypass the full scene text detector.
        h,w = frame.shape[:2]
        crops = [frame[round(h*648/720):round(h*674/720),round(w*l/1280):round(w*r/1280)]
                 for l,r in [(60,248),(1032,1220)]]
        raw,_ = self.ocr.text_recognizer(crops)
        return tuple(_clean_ocr_text(s) if score>=.6 else "" for s,score in raw)

    def observe_frame_ocr(
        self,
        frame_bgr: np.ndarray,
        world_frame: TrackedWorldFrame,
        read_overhead: bool = False,
    ) -> Tuple[str, str]:
        """Extract raw HUD active-carrier nameplates (orientation-safe: resolves Home vs Away side cleanly!)."""
        if self.ocr is None:
            return "", ""

        left_raw, right_raw = self._read_hud_names(frame_bgr)
        self._raw_hud_obs.append((world_frame.frame_idx, left_raw, right_raw))

        # Match each HUD side against BOTH rosters so Away-POV streams never assign Home names to Away!
        lh_u, lh_c = _match_roster_name(left_raw, self.home_names)
        la_u, la_c = _match_roster_name(left_raw, self.away_names)
        rh_u, rh_c = _match_roster_name(right_raw, self.home_names)
        ra_u, ra_c = _match_roster_name(right_raw, self.away_names)

        left_disp = lh_u if lh_c >= la_c else la_u
        right_disp = ra_u if ra_c >= rh_c else rh_u
        self.hud_samples[world_frame.frame_idx] = (left_disp or left_raw, right_disp or right_raw)

        # A fixed POV nameplate is not the ball carrier. Defer votes until we
        # can distinguish a changing plate from a static one across this VOD.
        if world_frame.ball is not None and world_frame.ball.source != "rts_imputed":
            from .possession import candidate
            carrier = candidate(world_frame)
            for slot, (name, side, confidence) in enumerate((
                (lh_u,"HOME",lh_c) if lh_c>=la_c else (la_u,"AWAY",la_c),
                (ra_u,"AWAY",ra_c) if ra_c>=rh_c else (rh_u,"HOME",rh_c),
            )):
                if name and confidence>=.90 and carrier and carrier.team == side:
                    self.hud_votes.append((slot,world_frame.frame_idx,carrier.track_id,name,confidence))

        if read_overhead:
            self._read_overhead(frame_bgr,world_frame)
        return left_disp, right_disp

    def _read_overhead(self, frame, wf):
        # Sparse white name text above individual players. Reject overlapping
        # candidates and run batched line recognition only on plausible text.
        h,w = frame.shape[:2]
        crops, candidates = [], []
        for p in wf.home_players + wf.away_players:
            if not p.cam_box or p.source not in ("main_cam","fused_cam_radar"):
                continue
            l,t,r,_ = p.cam_box
            cx = int((l+r)/2)
            x0,x1 = max(0,cx-round(.055*w)), min(w,cx+round(.055*w))
            y0,y1 = max(0,int(t)-round(.065*h)), int(t)-round(.018*h)
            if y1-y0<9 or x1-x0<32:
                continue
            patch = frame[y0:y1,x0:x1]
            mask = cv2.inRange(patch,(160,180,160),(255,255,255))
            rows = np.count_nonzero(mask,axis=1)
            if sum(rows>=6)<3:
                continue
            center = int(np.argmax(rows))
            a,b = max(0,center-round(.011*h)), min(len(rows),center+round(.011*h))
            xs = np.nonzero(mask[a:b])[1]
            if len(xs)<25 or np.ptp(xs)<w*.023 or abs(np.median(xs)+x0-cx)>.019*w:
                continue
            crops.append(patch[a:b,max(0,int(min(xs))-2):int(max(xs))+3])
            candidates.append(p)
        if not crops:
            return
        readings,_ = self.ocr.text_recognizer(crops)
        matched = defaultdict(list)
        for p,(raw,score) in zip(candidates,readings):
            name,conf = _match_roster_name(raw,self.home_names if p.team=="HOME" else self.away_names)
            if name and score>=.8 and conf>=.93:
                matched[name].append(p)
        for name,tracks in matched.items():
            if len(tracks)==1:
                tid = tracks[0].track_id
                self.overhead[tid][name]+=1
                self.evidence[tid,name].add(wf.frame_idx)
                self.votes[tid][name]+=4.
                if tracks[0].reid_emb is not None and len(self.pro_gallery[name])<24:
                    self.pro_gallery[name].append(tracks[0].reid_emb.copy())

    def solve_views(self, frames, cuts):
        """Assign independently per uninterrupted view, retaining match-wide HUD checks."""
        cuts=set(cuts)
        out={}
        seen=set()
        votes=Counter()
        initial=self.home_attacks_right
        self._ingest_hud()
        starts=[0]+[i for i,f in enumerate(frames) if i and f.frame_idx in cuts]+[len(frames)]
        for a,b in zip(starts,starts[1:]):
            view=frames[a:b]
            tids={p.track_id for f in view for p in f.home_players+f.away_players}
            if not tids:continue
            if seen.intersection(tids):raise ValueError('Track reused across views')
            seen.update(tids)
            self.home_attacks_right=initial
            out.update(self._assign(view,(),tids))
            votes[self.home_attacks_right]+=len(view)
        self.home_attacks_right=votes.most_common(1)[0][0] if votes else initial
        return out

    def solve_global_identities(self, frames: List[TrackedWorldFrame], cuts=()) -> Dict[int, Tuple[str, float]]:
        """Assign names only when repeated, independent visual evidence supports them."""
        self._ingest_hud()
        return self._assign(frames,cuts,set(self.direct)|set(self.overhead))

    def _ingest_hud(self):
        changing = {slot for slot in (0,1) if len([n for n,c in Counter(
            v[3] for v in self.hud_votes if v[0]==slot).items() if c>=2])>=2}
        for slot,idx,tid,name,confidence in self.hud_votes:
            if slot in changing and idx not in self.evidence[tid,name]:
                self.direct[tid][name]+=1
                self.evidence[tid,name].add(idx)
                self.votes[tid][name]+=confidence*3.5

    def _assign(self,frames,cuts,tids_in_view):
        signals_by_track = {tid:self.direct[tid]+self.overhead[tid] for tid in tids_in_view}
        totals = sum(signals_by_track.values(),Counter())

        track_stats: Dict[int, Dict] = {}
        for fr in frames:
            for p in fr.home_players + fr.away_players:
                st = track_stats.setdefault(
                    p.track_id,
                    {"team": p.team, "xs": [], "ys": [], "gk_cnt": 0, "embs": []},
                )
                st["xs"].append(p.x_m)
                st["ys"].append(p.y_m)
                if p.is_gk:
                    st["gk_cnt"] += 1
                if p.reid_emb is not None and len(st["embs"]) < 30:
                    st["embs"].append(p.reid_emb)

        # Auto-verify attacking direction directly from GK mean_x (prevents 2nd-half / left-attacking position inversion!)
        home_gks = [float(np.mean(st["xs"])) for st in track_stats.values() if st["team"] == "HOME" and st["gk_cnt"] > len(st["xs"]) * 0.4]
        away_gks = [float(np.mean(st["xs"])) for st in track_stats.values() if st["team"] == "AWAY" and st["gk_cnt"] > len(st["xs"]) * 0.4]
        if home_gks and away_gks:
            self.home_attacks_right = home_gks[0] < away_gks[0]
        elif home_gks:
            self.home_attacks_right = home_gks[0] < PITCH_LENGTH_M * 0.5

        # Build prototype DINOv2-S visual embedding per confirmed username
        gallery_proto: Dict[str, np.ndarray] = {}
        for u, vecs in self.pro_gallery.items():
            if vecs:
                m = np.mean(np.stack(vecs, axis=0), axis=0)
                n = float(np.linalg.norm(m))
                if n > 1e-6:
                    gallery_proto[u] = m / n

        # Propagate visual Re-ID similarity votes strictly within the SAME team
        for tid, st in track_stats.items():
            if not st["embs"]:
                continue
            t_proto = np.mean(np.stack(st["embs"], axis=0), axis=0)
            tn = float(np.linalg.norm(t_proto))
            if tn <= 1e-6:
                continue
            t_proto /= tn
            allowed = set(self.home_names if st["team"] == "HOME" else self.away_names)
            for u, g_proto in gallery_proto.items():
                if allowed and u not in allowed:
                    continue
                sim = float(np.dot(t_proto, g_proto))
                if sim >= 0.74:
                    self.votes[tid][u] += (sim - 0.68) * 5.0

        final_map: Dict[int, Tuple[str, float]] = {}
        role_label_map: Dict[int, str] = {}

        for team_name, roster in [("HOME", self.home_roster), ("AWAY", self.away_roster)]:
            tids = [tid for tid, st in track_stats.items() if st["team"] == team_name]
            if not tids:
                continue

            attacks_right = (team_name == "HOME") == self.home_attacks_right

            # Separate GK vs Outfield & compute RELATIVE formation coordinates + tactical role labels!
            gk_tids = [tid for tid in tids if track_stats[tid]["gk_cnt"] > len(track_stats[tid]["xs"]) * 0.45]
            outfield_coords: Dict[int, Tuple[float, float]] = {}
            for tid in tids:
                if tid in gk_tids:
                    role_label_map[tid] = "GK"
                    continue
                mx = float(np.mean(track_stats[tid]["xs"])) / PITCH_LENGTH_M
                my = float(np.mean(track_stats[tid]["ys"])) / PITCH_WIDTH_M
                att_x = mx if attacks_right else (1.0 - mx)
                # Left touchline in team's attacking perspective: y=0 when attacking right, y=1 when attacking left!
                att_y = my if attacks_right else (1.0 - my)
                outfield_coords[tid] = (att_x, att_y)

            # Sequential fragments can outnumber simultaneous players.
            inferred_roles = _infer_tactical_role_labels(outfield_coords) if len(outfield_coords)<=10 else {}
            for tid, (_, rlbl, _, _) in inferred_roles.items():
                role_label_map[tid] = rlbl

            cand_map: Dict[str, RosterPlayer] = {r.username: r for r in roster}
            for tid in tids:
                for u in self.votes.get(tid, {}):
                    if u not in cand_map:
                        cand_map[u] = RosterPlayer(u, "CM", "CM", "ANY", 60.0)
            cands = list(cand_map.values())

            if not cands:
                continue

            # Global Hungarian assignment combining OCR + DINOv2-S + Relative Depth + Flank + Role Compatibility!
            score_mat = np.zeros((len(tids), len(cands)), dtype=np.float64)
            for r_i, tid in enumerate(tids):
                is_gk = tid in gk_tids
                if is_gk:
                    trk_pg, trk_rel_x, trk_att_y = "GK", -0.25, 0.50
                else:
                    trk_pg, _, trk_rel_x, trk_att_y = inferred_roles.get(tid, ("CM", "CM", 0.50, 0.50))

                for c_i, rp in enumerate(cands):
                    # Signal A+B: OCR + DINOv2-S evidence
                    ev = float(self.votes.get(tid, {}).get(rp.username, 0.0))

                    # Signal C: Exact GK structural lock (NEVER put an outfielder in GK or GK outfield!)
                    if is_gk and rp.pos_group == "GK":
                        pos_score = 4.5
                    elif is_gk != (rp.pos_group == "GK"):
                        pos_score = -6.0
                    elif tid not in inferred_roles:
                        pos_score = 0.0
                    else:
                        # Signal D: Relative formation-depth match (high-press & low-block invariant!)
                        target_rel_x = REL_DEPTH_ANCHORS.get(rp.pos_group, 0.50)
                        depth_err = abs(trk_rel_x - target_rel_x)
                        pos_score = max(0.0, 2.2 - depth_err * 3.4)
                        # Bonus for exact inferred tactical role group match!
                        if trk_pg == rp.pos_group:
                            pos_score += 1.4
                        # Signal E: Flank compatibility (L/C/R)
                        if rp.flank == "L":
                            pos_score += 0.9 if trk_att_y < 0.40 else -0.8
                        elif rp.flank == "R":
                            pos_score += 0.9 if trk_att_y > 0.60 else -0.8
                        elif rp.flank == "C":
                            pos_score += 0.4 if 0.28 <= trk_att_y <= 0.72 else -0.4
                        # WB specifically loves wide touchline channels
                        if rp.pos_group == "WB":
                            wide_bonus = 1.0 if (trk_att_y <= 0.28 or trk_att_y >= 0.72) else -1.1
                            pos_score += wide_bonus

                    score_mat[r_i, c_i] = ev + pos_score + (rp.vpg_index / 450.0)

            ri, ci = linear_sum_assignment(-score_mat)
            for r_i, c_i in zip(ri, ci):
                tid = tids[r_i]
                rp = cands[c_i]
                ev = float(self.votes.get(tid, {}).get(rp.username, 0.0))
                conf = float(np.clip(0.58 + 0.10 * min(ev, 4.0), 0.50, 0.99)) if ev > 0 else 0.60
                final_map[tid] = (rp.username, round(conf, 3))

        # A recycled track number is not identity evidence. Restrict credit to
        # locally corroborated intervals, splitting at cuts and visibility gaps.
        from bisect import bisect_left, bisect_right
        segments = {}
        times = defaultdict(list)
        seen = {}
        epoch = 0
        cuts = set(cuts)
        for fr in frames:
            if not fr.is_live or fr.frame_idx in cuts:
                epoch += 1
                seen.clear()
            if not fr.is_live:
                continue
            for p in fr.home_players + fr.away_players:
                tid = p.track_id
                if tid not in final_map:
                    continue
                last, key = seen.get(tid,(-100,None))
                if fr.timestamp_s-last>.65:
                    key = (epoch,tid,fr.frame_idx)
                seen[tid] = (fr.timestamp_s,key)
                segments[fr.frame_idx,tid] = key
                if fr.frame_idx in self.evidence[tid,final_map[tid][0]]:
                    times[key].append(fr.timestamp_s)
        for fr in frames:
            for p in fr.home_players + fr.away_players:
                if p.track_id in final_map:
                    name, confidence = final_map[p.track_id]
                    signals = signals_by_track.get(p.track_id,Counter())
                    stamps=times.get(segments.get((fr.frame_idx,p.track_id)),())
                    start=bisect_left(stamps,fr.timestamp_s-3.1)
                    end=bisect_right(stamps,fr.timestamp_s+3.1)
                    if (end-start>=2 and signals[name] >= 2 and signals[name] >= .75*sum(signals.values())
                            and signals[name] >= .60*totals[name]):
                        p.username, p.id_conf = name, confidence
                if p.track_id in role_label_map:
                    p.role_label = role_label_map[p.track_id]
        return {p.track_id:(p.username,p.id_conf) for fr in frames for p in fr.home_players+fr.away_players if p.username}
