"""Verified cross-match Pro Clubs avatar-name -> vpg_user_id alias resolution.

Solves the ~24% custom-shirt-name blind spot (where streamers display Pro avatar names
like 'TOKUGAWA', 'MUSIALA', 'SENDEROS' instead of EA/PSN handles) using strictly
verifiable, reversible proofs stored in `player_avatar_aliases`.
"""
from __future__ import annotations

from collections import defaultdict
import re


def normalize_alias(text: str) -> str:
    return re.sub(r"[^A-Z0-9_]", "", str(text or "").upper())


def load_avatar_aliases(conn, *, club_slug: str = "", season: str = "", min_conf: float = 0.90) -> dict[str, int]:
    """Load non-revoked, unambiguous avatar aliases for OCR vocabulary expansion."""
    rows = conn.execute(
        """SELECT alias_key, vpg_user_id, confidence, user_confirmed
           FROM player_avatar_aliases
           WHERE revoked = 0 AND confidence >= ?
             AND (club_slug = '' OR club_slug = ?)
             AND (season = '' OR season = ?)
           ORDER BY user_confirmed DESC, confidence DESC""",
        (float(min_conf), club_slug, season),
    ).fetchall()
    by_key: dict[str, set[int]] = defaultdict(set)
    best: dict[str, int] = {}
    for key, uid, _conf, confirmed in rows:
        by_key[key].add(int(uid))
        if key not in best or confirmed:
            best[key] = int(uid)
    # Never return an ambiguous alias shared by multiple players in the same scope.
    return {k: uid for k, uid in best.items() if len(by_key[k]) == 1}


def upsert_alias(
    conn,
    alias_text: str,
    vpg_user_id: int,
    *,
    club_slug: str = "",
    season: str = "",
    proof_type: str = "manual",
    proof_match_id: int = 0,
    confidence: float = 1.0,
    user_confirmed: bool = False,
) -> bool:
    key = normalize_alias(alias_text)
    if len(key) < 2 or key.isdigit() or int(vpg_user_id) <= 0:
        return False
    conn.execute(
        """INSERT INTO player_avatar_aliases(
               alias_key, vpg_user_id, club_slug, season, proof_type,
               proof_match_id, confidence, user_confirmed, revoked
           ) VALUES(?,?,?,?,?,?,?,?,0)
           ON CONFLICT(alias_key, vpg_user_id, club_slug, season) DO UPDATE SET
               proof_type = CASE WHEN player_avatar_aliases.user_confirmed=1 THEN player_avatar_aliases.proof_type ELSE excluded.proof_type END,
               proof_match_id = CASE WHEN player_avatar_aliases.user_confirmed=1 THEN player_avatar_aliases.proof_match_id ELSE excluded.proof_match_id END,
               confidence = MAX(player_avatar_aliases.confidence, excluded.confidence),
               user_confirmed = MAX(player_avatar_aliases.user_confirmed, excluded.user_confirmed),
               revoked = 0""",
        (
            key,
            int(vpg_user_id),
            club_slug,
            season,
            proof_type,
            int(proof_match_id),
            float(confidence),
            int(bool(user_confirmed)),
        ),
    )
    return True


def revoke_alias(conn, alias_text: str, vpg_user_id: int) -> int:
    key = normalize_alias(alias_text)
    return conn.execute(
        "UPDATE player_avatar_aliases SET revoked = 1 WHERE alias_key = ? AND vpg_user_id = ?",
        (key, int(vpg_user_id)),
    ).rowcount


def resolve_from_hud_facts(conn, match_id: int, ctx: dict, facts: list) -> int:
    """Bind Pro avatar names to VPG UIDs using Lobby / HT / FT screens and VPG stat reconciliation.

    Proof 1 (`lobby_ht_ft`, conf=0.99): Lobby/HT card shows both EA handle (matching roster) + avatar name.
    Proof 2 (`vpg_stat_reconciled`, conf=0.97): Goal/ratings row matches a UNIQUE participant on
        that club's VPG `player_matches` record by exact position + goal/assist count.
    """
    roster = ctx.get("roster") or ()
    season = str(ctx.get("season") or "")
    # Map normalized username/handle -> (uid, club_slug, pos, goals, assists)
    by_name: dict[str, tuple] = {}
    by_pos_stats: dict[tuple, list[tuple]] = defaultdict(list)
    for row in roster:
        uid = int(row[0])
        uname = normalize_alias(row[1])
        club_slug = str(row[3] or "")
        pos = str(row[4] or "").upper()
        goals = int(row[7] or 0) if len(row) > 7 else 0
        assists = int(row[8] or 0) if len(row) > 8 else 0
        entry = (uid, club_slug, pos, goals, assists)
        if uname:
            by_name[uname] = entry
        if goals > 0 or assists > 0:
            by_pos_stats[(pos, goals, assists)].append(entry)

    added = 0
    for f in facts:
        for pr in getattr(f, "player_rows", ()) or ():
            avatar = normalize_alias(pr.get("avatar_name", ""))
            handle = normalize_alias(pr.get("handle", ""))
            pos = str(pr.get("position", "")).upper()
            if not avatar or avatar == handle:
                continue
            # Proof 1: Direct handle co-occurrence on Lobby/HT/FT screen
            if handle and handle in by_name:
                uid, club_slug, *_ = by_name[handle]
                if upsert_alias(
                    conn,
                    avatar,
                    uid,
                    club_slug=club_slug,
                    season=season,
                    proof_type="lobby_ht_ft",
                    proof_match_id=match_id,
                    confidence=0.99,
                ):
                    added += 1
                continue
            # Proof 2: Unique VPG stat + position reconciliation
            g = int(pr.get("goals") or 0)
            a = int(pr.get("assists") or 0)
            if pos and (g > 0 or a > 0):
                matches = by_pos_stats.get((pos, g, a), ())
                if len(matches) == 1:
                    uid, club_slug, *_ = matches[0]
                    if upsert_alias(
                        conn,
                        avatar,
                        uid,
                        club_slug=club_slug,
                        season=season,
                        proof_type="vpg_stat_reconciled",
                        proof_match_id=match_id,
                        confidence=0.97,
                    ):
                        added += 1
    return added


def resolve_cross_match_roles(
    conn,
    club_slug: str,
    season: str,
    observations: list[tuple[int, str, str, int]],
) -> int:
    """Bind recurring unmapped avatar strings appearing at the same unique role across >=2 matches.

    `observations`: list of `(match_id, avatar_text, role_code, unique_roster_uid_for_role)`.
    Requires >=2 distinct matches with zero UID contradiction.
    """
    by_pair: dict[tuple[str, str], dict[int, set[int]]] = defaultdict(lambda: defaultdict(set))
    for mid, avatar_text, role_code, uid in observations:
        key = normalize_alias(avatar_text)
        if len(key) < 3 or key.isdigit() or not role_code or uid <= 0:
            continue
        by_pair[(key, role_code.upper())][int(uid)].add(int(mid))

    added = 0
    for (key, _role), uid_map in by_pair.items():
        if len(uid_map) != 1:
            continue
        uid, mids = next(iter(uid_map.items()))
        if len(mids) >= 2:
            if upsert_alias(
                conn,
                key,
                uid,
                club_slug=club_slug,
                season=season,
                proof_type="cross_match_role",
                proof_match_id=max(mids),
                confidence=0.94,
            ):
                added += 1
    return added
