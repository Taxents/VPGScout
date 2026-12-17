"""Fetch fresh, PII-stripped VPG Season 20 data (tables, matches, formations) into 06_data/vpg_api/."""

import concurrent.futures
import csv
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "06_data" / "vpg_api"
RAW_DIR = OUT_DIR / "raw"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/130.0.0.0 Safari/537.36",
    "Accept": "application/json",
}

LEAGUES = [
    ("Esports-Premier-PS5", "Esports Premier", "T1"),
    ("Elite-Pro", "Elite Pro", "T2a"),
    ("Elite-A", "Elite A", "T2"),
    ("Elite-B", "Elite B", "T2"),
    ("Elite-C", "Elite C", "T2"),
    ("English-Premier-CP", "UK Premier", "T2_UK"),
]

CUTOFF_ISO = "2026-12-07T23:59:59+00:00"


def vpg_get(path):
    url = f"https://api.virtualprogaming.com/public/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_all_matches(slug):
    results = []
    seen = set()
    offset = 0
    while True:
        d = vpg_get(f"leagues/{slug}/matches/?status=complete&limit=30&offset={offset}")
        batch = d.get("data") or []
        if not batch:
            break
        added = 0
        for m in batch:
            mid = m.get("id")
            if mid not in seen:
                seen.add(mid)
                results.append(m)
                added += 1
        total = d.get("count") or 0
        offset += 30
        if offset >= total or added == 0 or offset > 1200:
            break
    return results


def fetch_match_detail(mid):
    try:
        m = vpg_get(f"matches/{mid}/")
        return mid, {
            "home_slug": m.get("home_slug") or "",
            "away_slug": m.get("away_slug") or "",
            "home_formation": m.get("home_formation") or "",
            "away_formation": m.get("away_formation") or "",
            "home_reported": bool(m.get("home_reported")),
            "away_reported": bool(m.get("away_reported")),
        }
    except Exception:
        return mid, {}


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)

    table_rows = []
    match_rows = []
    team_match_rows = []
    manifest = {
        "pulled_utc": datetime.now(timezone.utc).isoformat(),
        "season": "S20 (FC 27)",
        "leagues": {},
    }

    for slug, name, tier in LEAGUES:
        print(f"Fetching {name} ({slug})...", flush=True)
        tbl = vpg_get(f"leagues/{slug}/table/")
        slug_by_name = {row.get("team_name", ""): row.get("team_slug", "") for row in tbl}

        for pos, row in enumerate(tbl, start=1):
            table_rows.append({
                "league_slug": slug,
                "league_name": name,
                "tier": tier,
                "position": pos,
                "team_name": row.get("team_name", ""),
                "team_abbr": row.get("team_abbr", ""),
                "team_slug": row.get("team_slug", ""),
                "played": row.get("played", 0),
                "wins": row.get("wins", 0),
                "draws": row.get("draws", 0),
                "losses": row.get("losses", 0),
                "goals_for": row.get("score_for", 0),
                "goals_against": row.get("score_against", 0),
                "goal_diff": (row.get("score_for") or 0) - (row.get("score_against") or 0),
                "points": row.get("points", 0),
            })

        raw_matches = fetch_all_matches(slug)
        # Filter out future auto-forfeits for folded teams
        played_matches = [
            m for m in raw_matches
            if str(m.get("datetime") or "") <= CUTOFF_ISO
        ]

        # Fetch formation/detail for recent played matches (polite concurrency to avoid rate limit)
        detail_map = {}
        if slug in ("Esports-Premier-PS5", "Elite-Pro", "Elite-A"):
            detail_ids = [
                m["id"] for m in played_matches
                if str(m.get("datetime") or "") >= "2026-11-24"
                and "FOLD" not in str(m.get("home_name") or "").upper()
                and "FOLD" not in str(m.get("away_name") or "").upper()
            ][:90]
            print(f"  Fetching formation details for {len(detail_ids)} recent post-Nov-24 matches...", flush=True)
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
                for mid, det in ex.map(fetch_match_detail, detail_ids):
                    if det:
                        detail_map[mid] = det

        raw_payload = {
            "league_slug": slug,
            "league_name": name,
            "tier": tier,
            "table": tbl,
            "matches": played_matches,
            "details": detail_map,
        }
        (RAW_DIR / f"vpg_s20_{slug}.json").write_text(json.dumps(raw_payload, indent=2), encoding="utf-8")

        for m in played_matches:
            mid = m["id"]
            det = detail_map.get(mid, {})
            hname = m.get("home_name") or ""
            aname = m.get("away_name") or ""
            is_fold = ("FOLD" in hname.upper()) or ("FOLD" in aname.upper())
            hs, as_ = m.get("home_score"), m.get("away_score")
            hform = det.get("home_formation", "")
            aform = det.get("away_formation", "")
            is_forfeit = is_fold or (
                det and (not det.get("home_reported") or not det.get("away_reported"))
                and ((hs == 3 and as_ == 0) or (hs == 0 and as_ == 3))
            )
            mr = {
                "match_id": mid,
                "league_slug": slug,
                "league_name": name,
                "tier": tier,
                "datetime": m.get("datetime") or "",
                "match_day": m.get("match_day"),
                "home_team": hname,
                "home_slug": det.get("home_slug") or slug_by_name.get(hname, ""),
                "away_team": aname,
                "away_slug": det.get("away_slug") or slug_by_name.get(aname, ""),
                "home_score": hs,
                "away_score": as_,
                "home_formation": hform,
                "away_formation": aform,
                "is_forfeit": bool(is_forfeit),
            }
            match_rows.append(mr)
            if hs is not None and as_ is not None:
                for side, team, tslug, opp, gf, ga, form in [
                    ("home", mr["home_team"], mr["home_slug"], mr["away_team"], hs, as_, hform),
                    ("away", mr["away_team"], mr["away_slug"], mr["home_team"], as_, hs, aform),
                ]:
                    res = "W" if gf > ga else ("D" if gf == ga else "L")
                    team_match_rows.append({
                        "match_id": mid,
                        "league_slug": slug,
                        "league_name": name,
                        "tier": tier,
                        "datetime": mr["datetime"],
                        "match_day": mr["match_day"],
                        "side": side,
                        "team": team,
                        "team_slug": tslug,
                        "opponent": opp,
                        "goals_for": gf,
                        "goals_against": ga,
                        "result": res,
                        "formation": form,
                        "is_forfeit": bool(is_forfeit),
                    })

        manifest["leagues"][slug] = {
            "name": name,
            "tier": tier,
            "teams": len(tbl),
            "played_matches_through_cutoff": len(played_matches),
            "matches_with_formations": len(detail_map),
        }
        print(f"  -> {len(tbl)} teams, {len(played_matches)} matches ({len(detail_map)} with formations)", flush=True)

    def write_csv(path, rows):
        if not rows:
            return
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)

    write_csv(OUT_DIR / "vpg_s20_tables.csv", table_rows)
    write_csv(OUT_DIR / "vpg_s20_matches.csv", match_rows)
    write_csv(OUT_DIR / "vpg_s20_team_matches.csv", team_match_rows)
    (RAW_DIR / "_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Saved {len(table_rows)} table rows, {len(match_rows)} match rows, {len(team_match_rows)} team-match rows.")


if __name__ == "__main__":
    main()
