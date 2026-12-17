"""Audit local publication decisions and snapshot a consistent read-only source."""
import hashlib
import json
import sqlite3
import tempfile
from pathlib import Path
from contextlib import closing

ROOT = Path(__file__).resolve().parents[1] / "siege-studio"
DB = ROOT / "dist/data/vpg_intelligence.sqlite"
TRIALS = ROOT / "validation/active-three-camera-20261213"


def reader(file):
    c = sqlite3.connect(Path(file).resolve().as_uri() + "?mode=ro", uri=True)
    c.row_factory = sqlite3.Row
    return c


def snapshot(source, target):
    """Refuse overwrites. Restore into an independent DB and compare all logical rows."""
    target = Path(target)
    target.parent.mkdir(exist_ok=True, parents=True)
    target.touch(exist_ok=False)
    with closing(reader(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
    with tempfile.TemporaryDirectory() as tmp, closing(reader(target)) as backup, closing(
            sqlite3.connect(Path(tmp) / "restored.sqlite")) as restored:
        backup.backup(restored)
        def digest(c):
            if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("integrity check failed")
            h = hashlib.sha256()
            for row in c.iterdump():
                h.update(row.encode())
            return h.hexdigest()
        expected = digest(backup)
        if expected != digest(restored):
            raise ValueError("restore differs")
        return expected


def document(raw):
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except (TypeError, ValueError):
        return {}


def audit(c, trials):
    c.executescript((ROOT / "src/published.sql").read_text(encoding="utf-8"))
    results = []
    for row in c.execute("""SELECT m.run_id,m.match_id,m.coverage_json,
      q.status='DONE' AS done, f.status='complete' AND f.is_forfeit=0 AS fixture,
      f.league_slug=m.league_slug AS league, f.home_team=m.home_team AND f.away_team=m.away_team AS teams,
      m.score_str=(f.home_score || '-' || f.away_score) AS score,
      q.vod_url=m.vod_url AND length(m.vod_url)>0 AS source,
      EXISTS(SELECT 1 FROM approved_runs a WHERE a.run_id=m.run_id) AS approved
      FROM vod_runs_meta m LEFT JOIN vod_processing_queue q ON q.match_id=m.match_id AND q.run_id=m.run_id
      LEFT JOIN fixtures f ON f.match_id=m.match_id"""):
        cov = document(row["coverage_json"])
        checks = cov.get("checks")
        if not isinstance(checks, dict):
            checks = {}
        reasons = [k for k in ("done","fixture","league","teams","score","source") if not row[k]]
        if cov.get("verified") is not True:
            reasons.append("verified")
        reasons.extend("checks."+k for k in sorted(set(checks) | set("clock teams score control ball players".split()))
                       if checks.get(k) is not True)
        results.append(dict(run=row["run_id"], fixture=row["match_id"], approved=bool(row["approved"]),
                            withheld=reasons))
    revisions = []
    manifests=(sorted(Path(trials).glob("*/manifest.json")) if isinstance(trials,(str,Path))
               else [Path(path)/"manifest.json" for path in trials])
    for file in manifests:
        m = json.loads(file.read_bytes())
        payload = file.with_name("timeline.json").read_bytes()
        d = json.loads(payload)
        if (hashlib.sha256(payload).hexdigest() != m["revision"] or d["id"] != m["fixture"]
                or len(d["frames"]) != m["frames"] or d["analysis_eligible"] != m["analysis_eligible"]):
            raise ValueError(f"invalid trial {file}")
        revisions.append(dict(m, matching_fixture_runs=sum(r["fixture"]==m["fixture"] for r in results)))
    return dict(stored_runs=results, trials=revisions, approved_players=c.execute(
        "SELECT count(*) FROM approved_player_stats").fetchone()[0])


if __name__ == "__main__":
    from .scouting_report_cache import active_sources
    with closing(reader(DB)) as source:
        print(json.dumps(audit(source,active_sources(DB)),indent=2))
