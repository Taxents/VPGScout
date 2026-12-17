"""Isolated review ledger. No writes to the VPG database or approved views."""
import json
import sqlite3
from pathlib import Path
from .scouting_actions import decode
from .scouting_identity import fragments
from .scouting_audit import DB


def open_review(file):
    if Path(file).resolve()==DB.resolve():
        raise ValueError("use a separate review database")
    c = sqlite3.connect(file, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.executescript("""
    PRAGMA foreign_keys=ON;
    CREATE TABLE IF NOT EXISTS review_sources(
      revision TEXT PRIMARY KEY, fixture INTEGER NOT NULL, payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS review_decisions(
      id INTEGER PRIMARY KEY, revision TEXT NOT NULL REFERENCES review_sources,
      slot INTEGER NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, uid INTEGER,
      author TEXT NOT NULL, reason TEXT NOT NULL, supersedes INTEGER UNIQUE REFERENCES review_decisions,
      created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE VIEW IF NOT EXISTS current_decisions AS SELECT d.* FROM review_decisions d
      WHERE NOT EXISTS(SELECT 1 FROM review_decisions r WHERE r.supersedes=d.id);
    CREATE TABLE IF NOT EXISTS review_credits(
      revision TEXT REFERENCES review_sources, start INTEGER, uid INTEGER, outcome TEXT,
      decision INTEGER REFERENCES review_decisions, PRIMARY KEY(revision,start));
    CREATE TABLE IF NOT EXISTS outcome_decisions(
      id INTEGER PRIMARY KEY, revision TEXT NOT NULL REFERENCES review_sources,
      start INTEGER NOT NULL, verdict TEXT NOT NULL CHECK(verdict IN ('loss','retained','excluded','unknown')),
      author TEXT NOT NULL, reason TEXT NOT NULL, supersedes INTEGER UNIQUE REFERENCES outcome_decisions,
      created TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE VIEW IF NOT EXISTS current_outcomes AS SELECT d.* FROM outcome_decisions d
      WHERE NOT EXISTS(SELECT 1 FROM outcome_decisions r WHERE r.supersedes=d.id);
    CREATE VIEW IF NOT EXISTS reviewed_possessions AS
      SELECT c.revision,c.start,c.uid,c.decision AS identity_decision,
        o.id AS outcome_decision,coalesce(o.verdict,'unknown') AS verdict
      FROM review_credits c LEFT JOIN current_outcomes o ON c.revision=o.revision AND c.start=o.start;
    """)
    return c


def register(c, revision, fixture, frames, roster, excluded=()):
    if set(roster)!=set(range(2)) or set(roster[0]) & set(roster[1]):
        raise ValueError("invalid sides")
    payload = json.dumps(dict(roster={k:sorted(v) for k,v in roster.items()},
        fragments=sorted(fragments(frames)),actions=decode(frames,excluded)["spells"],
        live_ticks=sum(f["live"] for f in frames)),
        sort_keys=True, separators=(",",":"))
    c.execute("INSERT OR IGNORE INTO review_sources VALUES(?,?,?)",(revision,fixture,payload))
    if tuple(c.execute("SELECT fixture,payload FROM review_sources WHERE revision=?",(revision,)).fetchone())!=(fixture,payload):
        raise ValueError("revision already registered with different evidence")


def decide(c, revision, slot, start, end, uid, author, reason, previous=None):
    if not author.strip() or not reason.strip() or not all(type(x)==int for x in (slot,start,end)) or end<=start:
        raise ValueError("invalid correction")
    c.execute("BEGIN IMMEDIATE")
    try:
        row = c.execute("SELECT payload FROM review_sources WHERE revision=?",(revision,)).fetchone()
        if not row:
            raise ValueError("unknown revision")
        payload = json.loads(row[0])
        if not any(k==slot and a<=start<end<=b for a,b,k in payload["fragments"]):
            raise ValueError("outside supported fragment")
        if uid is not None and (type(uid)!=int or uid<=0 or uid not in payload["roster"][str(slot//11)]):
            raise ValueError("participant not on side")
        if previous is not None and not c.execute("""SELECT 1 FROM current_decisions
            WHERE id=? AND revision=? AND slot=? AND start=? AND end=?""",
            (previous,revision,slot,start,end)).fetchone():
            raise ValueError("stale correction")
        if c.execute("""SELECT 1 FROM current_decisions WHERE revision=? AND id IS NOT ?
             AND uid IS NOT NULL AND (slot=? OR uid=?) AND start<? AND end>?""",
             (revision,previous,slot,uid,end,start)).fetchone():
            raise ValueError("overlapping attribution")
        decision = c.execute("""INSERT INTO review_decisions
          (revision,slot,start,end,uid,author,reason,supersedes) VALUES(?,?,?,?,?,?,?,?)""",
          (revision,slot,start,end,uid,author,reason,previous)).lastrowid
        c.execute("DELETE FROM review_credits WHERE revision=?",(revision,))
        for spell in payload["actions"]:
            c.execute("""INSERT INTO review_credits SELECT revision,?,uid,?,id FROM current_decisions
              WHERE revision=? AND slot=? AND start<=? AND end>=? AND uid IS NOT NULL""",
              (spell["start"],spell["outcome"],revision,spell["slot"],spell["start"],spell["end"]))
        c.commit()
        return decision
    except BaseException:
        c.rollback()
        raise


def undo(c, decision, author, reason):
    row = c.execute("""SELECT d.*,p.uid AS prior FROM current_decisions d
             LEFT JOIN review_decisions p ON p.id=d.supersedes WHERE d.id=?""",(decision,)).fetchone()
    if not row:
        raise ValueError("stale decision")
    return decide(c,row["revision"],row["slot"],row["start"],row["end"],row["prior"],author,reason,decision)


def loss_summary(c, revision, uid):
    rows = c.execute("SELECT start,outcome FROM review_credits WHERE revision=? AND uid=? ORDER BY start",
                     (revision,uid)).fetchall()
    n = len(rows)
    losses = sum(r["outcome"]=="turnover" for r in rows)
    resolved = n-sum(r["outcome"]=="unresolved" for r in rows)
    return dict(review_only=True, losses=losses,resolved=resolved,unresolved=n-resolved,
                possible_fraction=[losses/n,(losses+n-resolved)/n] if n else None,
                starts=[r["start"] for r in rows])


def outcome(c, revision, start, verdict, author, reason, previous=None):
    """Outcome belongs to the spell. Changing its actor must never move the event."""
    if (type(start)!=int or verdict not in ("loss","retained","unknown","excluded")
            or not author.strip() or not reason.strip()):
        raise ValueError("invalid outcome")
    c.execute("BEGIN IMMEDIATE")
    try:
        row=c.execute("SELECT payload FROM review_sources WHERE revision=?",(revision,)).fetchone()
        if not row or not any(s["start"]==start for s in json.loads(row[0])["actions"]):
            raise ValueError("unknown control spell")
        existing=c.execute("SELECT id FROM current_outcomes WHERE revision=? AND start=?",
                           (revision,start)).fetchone()
        if (existing[0] if existing else None)!=previous:
            raise ValueError("stale outcome")
        decision=c.execute("""INSERT INTO outcome_decisions(revision,start,verdict,author,reason,supersedes)
            VALUES(?,?,?,?,?,?)""",(revision,start,verdict,author,reason,previous)).lastrowid
        c.commit()
        return decision
    except BaseException:
        c.rollback()
        raise


def reviewed_rate(c,revision,uid):
    rows=[dict(r) for r in c.execute("""SELECT start,verdict FROM reviewed_possessions
         WHERE revision=? AND uid=? ORDER BY start""",(revision,uid))]
    losses=sum(r["verdict"]=="loss" for r in rows)
    resolved=losses+sum(r["verdict"]=="retained" for r in rows)
    unknown=sum(r["verdict"]=="unknown" for r in rows)
    n=resolved+unknown
    # Report the exact subset only. No ranking or estimate of unobserved spells.
    return dict(review_only=True,publication=False,losses=losses,resolved=resolved,unknown=unknown,
                excluded=len(rows)-n,events=rows,
                sensitivity_per_100=[100*losses/n,100*(losses+unknown)/n] if n else None,
                per_100=100*losses/resolved if resolved and not unknown else None)
