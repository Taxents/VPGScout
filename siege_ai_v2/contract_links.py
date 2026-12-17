"""Add provider identity evidence to cached contracts without rewriting the roster."""
import argparse
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import tempfile

from .baseline import DB, LAB, read, save, digest, now
from .preservation import backup, check, restore, link_saved_data


def attach(c, source, expected, rehearsal=None):
    if c.in_transaction:
        raise ValueError('Expected independent transaction')
    stamp = source['utc']
    if not datetime.fromisoformat(stamp).tzinfo:
        raise ValueError('Missing source timezone')
    with c:
        c.execute('BEGIN IMMEDIATE')
        link_saved_data(c, expected)
        c.execute("""CREATE TABLE IF NOT EXISTS studio_club_ids(
            team_slug TEXT PRIMARY KEY COLLATE NOCASE,vpg_team_id INTEGER NOT NULL UNIQUE)""")
        matched = 0
        for slug, rows in source['clubs'].items():
            cached = {u for u, in c.execute('SELECT username FROM club_contracts WHERE team_slug=?', (slug,))}
            if not cached or not rows or not slug.strip():
                raise ValueError('Unknown or empty club')
            team = rows[0]['team_id']
            users, names = set(), set()
            for row in rows:
                u, uid = row['username'], row['user_id']
                if (any(type(i) is not int or i <= 0 for i in (team, uid, row['team_id']))
                        or row['team_id'] != team or row['status'] != 'active'
                        or not u.strip() or uid in users or u.casefold() in names):
                    raise ValueError('Invalid contract data')
                users.add(uid)
                names.add(u.casefold())
                if u not in cached:
                    continue
                matched += 1
                c.execute("""INSERT INTO studio_aliases VALUES(?,?,?,?,?,'contract')
                    ON CONFLICT(vpg_user_id,handle,team_slug,origin) DO UPDATE SET
                    first_seen=min(first_seen,excluded.first_seen),last_seen=max(last_seen,excluded.last_seen)
                    WHERE excluded.first_seen<first_seen OR excluded.last_seen>last_seen""", (uid,u,slug,stamp,stamp))
            if not names.intersection(u.casefold() for u in cached):
                raise ValueError('No matching contracts')
            c.execute('INSERT INTO studio_club_ids VALUES(?,?) ON CONFLICT(team_slug) DO NOTHING', (slug,team))
            if not c.execute('SELECT 1 FROM studio_club_ids WHERE team_slug=? AND vpg_team_id=?', (slug,team)).fetchone():
                raise ValueError('Conflicting club ID')
        states = link_saved_data(c, expected)
        result = dict(states=states, exact_matches=matched, clubs=len(source['clubs']))
        if rehearsal is not None and result != rehearsal:
            raise ValueError('References differ from rehearsal')
        if check(c) != expected:
            raise ValueError('Original roster changed')
        return result


def deploy(path, apply=False):
    source = json.loads(path.read_text(encoding='utf-8-sig'))
    folder = backup()
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp)/'copy.sqlite'
        expected = restore(folder, copy)['tables']
        with closing(sqlite3.connect(copy)) as c:
            result = attach(c, source, expected)
            changes = c.total_changes
            attach(c, source, expected, result)
            if c.total_changes != changes:
                raise ValueError('Non-idempotent migration')
        restore(folder, Path(tmp)/'rollback.sqlite')
    if apply:
        with closing(sqlite3.connect(DB)) as c:
            attach(c, source, expected, result)
        with closing(read()) as c:
            if check(c) != expected:
                raise ValueError('Readback mismatch')
    return dict(result, applied=apply, backup=folder.name, utc=now(), source_sha256=digest(path))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    report = deploy(LAB/'contract-sources.json', args.apply)
    save(LAB/('r0-contracts.json' if args.apply else 'r0-contracts-dry.json'), report)
    print(report)
