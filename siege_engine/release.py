"""Versioned Studio installations. Never replace a library with a stale snapshot.

Prepare builds an independent application with a fresh online SQLite backup.
Upgrade requires a successful rehearsal for this exact binary and user data.
Rollback forks the latest state for the pinned client. The upgraded library,
video history and source recordings remain available after rollback.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import os

from siege_ai_v2.preservation import backup, check, protected, restore, verify
from siege_ai_v2.queue_lease import worker_lock
from . import legacy_bundle
from .publication import import_reports
from .store import connect, context, install, recover_expired, table, write
from .tracking.timeline import Timeline

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siege-studio"
DB = "vpg_intelligence.sqlite"
EXE = "siege-studio.exe"
SOURCE = APP / "dist"
CANDIDATE = APP / "target/release" / EXE
ARCHIVE = ROOT / "archive/legacy_v1"
RECEIPT = "engine-v3.json"


def checksum(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def engine_digest():
    """Bind the candidate to the worker, anonymous field solver and detector weights."""
    from .tracking.field import identity
    from .vision.deployment import identity as vision_identity
    h = hashlib.sha256()
    h.update((vision_identity() or "portable").encode())
    binary = identity()
    h.update(binary[1]["binary"].encode() if binary else b"local")
    for p in sorted((APP/"runtime/weights").glob("*.pt")):
        if p.resolve()!=p.absolute():
            raise ValueError("Redirected recognition weights")
        h.update(p.name.encode()+bytes.fromhex(checksum(p)))
    for folder in ("siege_engine", "siege_ai_v2", "config"):
        for p in sorted((ROOT / folder).rglob("*")):
            if (not p.is_file() or "tests" in p.parts or "__pycache__" in p.parts or
                    p.suffix not in {".py", ".sql", ".html", ".js", ".css", ".json", ".pt", ".npy", ".npz"}):
                continue
            if p.resolve() != p.absolute():
                raise ValueError("Redirected engine resource")
            h.update(p.relative_to(ROOT).as_posix().encode() + b"\0" + bytes.fromhex(checksum(p)))
    return h.hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def save(p, data):
    if p.exists():
        raise FileExistsError(p)
    with tempfile.TemporaryDirectory(dir=p.parent, prefix="receipt-") as directory:
        tmp = Path(directory) / p.name
        with tmp.open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        if p.exists():
            raise FileExistsError(p)
        os.rename(tmp, p)


def fresh_copy(src, dest):
    if not src.is_file() or src.is_symlink():
        raise ValueError(f"Expected a local regular file at {src}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as a, dest.open("xb") as b:
        shutil.copyfileobj(a, b, 1024 * 1024)
    if checksum(src) != checksum(dest):
        raise ValueError(f"Copy mismatch at {dest}")
    return dest


def duplicate(src, dst):
    """SQLite backup includes commits still in WAL. Ignore mutex databases."""
    if dst.exists() or src.is_symlink():
        raise FileExistsError(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(src, read_only=True)) as a, closing(sqlite3.connect(dst)) as b:
        a.backup(b)
        if b.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError(f"Corrupt database at {src}")


def clone_data(source, target, *, full):
    """Copy only within an explicitly new installation, never over a working app."""
    target.mkdir(parents=True, exist_ok=False)
    for p in sorted(source.rglob("*")):
        if p.is_symlink() or p.is_junction() or not p.resolve().is_relative_to(source.resolve()):
            raise ValueError(f"Refusing a redirected data path at {p}")
        if not p.is_file():
            continue
        rel = p.relative_to(source)
        if p.name.endswith(("-shm", "-wal", "-journal", ".lock", ".worker.sqlite", ".pre_v3.bak")):
            continue
        if p.suffix == ".sqlite":
            if full or rel.as_posix() in (DB, "scouting-jobs.sqlite", "scouting-requests.sqlite",
                                          "scouting-dossiers/identity-holds.sqlite"):
                duplicate(p, target / rel)
        elif full:
            fresh_copy(p, target / rel)


def audit(db, expected):
    with closing(connect(db, read_only=True)) as c:
        check(c)
        verified = verify(c, expected)
        if c.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Broken foreign keys")
        if c.execute("""SELECT 1 FROM active_video_credits JOIN video_suppressed
                   ON fixture=match_id AND uid=vpg_user_id LIMIT 1""").fetchone():
            raise ValueError("Withdrawn identity appeared in a player profile")
        if c.execute("""SELECT 1 FROM player_highlights GROUP BY vpg_user_id
                        HAVING count(*)>3 LIMIT 1""").fetchone():
            raise ValueError("Highlight cap exceeded")
        from .replay import lookup, validate_pair
        total = replay_bytes = replay_count = clip_bytes = clips = 0
        for mid, revision, roster, file, sha in c.execute("""SELECT match_id,revision_sha,roster_sha,timeline_path,timeline_sha
                FROM video_active JOIN match_video_runs USING(match_id,revision_sha)"""):
            if context(c, mid)["sha"] != roster:
                raise ValueError(f"Roster changed on {mid}")
            p = (db.parent / file).resolve(strict=True)
            if not p.is_relative_to(db.parent.resolve()):
                raise ValueError("Timeline outside this library")
            base = Timeline.load(p, sha)
            if base.meta["match_id"] != mid or file != f"timelines/{mid}/{revision}.npz":
                raise ValueError(f"Unbound timeline for {mid}")
            total += p.stat().st_size
            if table(c, "video_replays"):
                row = c.execute("""SELECT supported_ticks,interruptions,longest FROM video_replays
                        WHERE match_id=? AND revision_sha=? AND state='ready'""", (mid, revision)).fetchone()
                if row:
                    reference = lookup(c, mid, revision, sha)
                    if not reference:
                        raise ValueError(f"Invalid replay for {mid}")
                    path = db.parent / reference[0]
                    if path.resolve(strict=True) != path.absolute():
                        raise ValueError("Redirected playback file")
                    stats = validate_pair(base, Timeline.load(path, reference[1]))
                    if tuple(stats[k] for k in ("supported", "interruptions", "longest")) != row:
                        raise ValueError(f"Incorrect playback totals for {mid}")
                    replay_count += 1
                    replay_bytes += path.stat().st_size
        for uid, event, file, sha, size in c.execute("""SELECT vpg_user_id,event_id,
                local_mp4_path,sha256,bytes FROM player_highlights WHERE local_mp4_path IS NOT NULL"""):
            path = db.parent / file
            if (file != f"highlights/{uid}/{event}.mp4" or path.resolve(strict=True) != path.absolute()
                    or not path.resolve().is_relative_to((db.parent/"highlights").resolve())
                    or path.stat().st_size != size or checksum(path) != sha
                    or not c.execute("""SELECT 1 FROM active_video_credits
                        WHERE vpg_user_id=? AND event_id=? AND duty='actor'""", (uid, event)).fetchone()):
                raise ValueError("Invalid cached highlight")
            clips += 1
            clip_bytes += size
        counts = {name: c.execute(f"SELECT count(*) FROM {name}").fetchone()[0] for name in
                  ("video_active", "active_video_credits", "player_video_observations",
                   "player_highlights", "studio_analysis_stages", "studio_analysis_attempts",
                   "report_jobs", "identity_holds", "player_ratings")}
        return dict(counts=counts, track_bytes=total, replay_count=replay_count,
                    replay_bytes=replay_bytes, cached_clips=clips, clip_bytes=clip_bytes,
                    protected={k:v["rows"] for k,v in verified.items()})


def refresh(exe, db):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    result = subprocess.run([exe, "--refresh-scouting", db], capture_output=True, timeout=180,
                            creationflags=flags)
    if result.returncode:
        raise RuntimeError(f"Rating refresh failed ({result.returncode}) " +
                           result.stderr.decode("utf8", "replace")[-1400:])


def require_closed():
    """Never install a build over an active client. Fail closed on a denied process query."""
    if os.name == "nt":
        import psutil
        seen_self = False
        me = os.getpid()
        for proc in psutil.process_iter(["pid", "name"]):
            info = proc.info
            if info.get("pid") == me:
                seen_self = True
            name = (info.get("name") or "").lower()
            if (name.startswith("siege-studio") and name.endswith(".exe")) or name == "fc27.exe":
                raise BlockingIOError("Close Studio and FC 27 before updating. Process verification is required.")
        if not seen_self:
            raise BlockingIOError("Close Studio and FC 27 before updating. Process verification is required.")


def build(db, exe, evidence, snapshot_dir, owner):
    manifest = read(snapshot_dir / "manifest.json")
    expected = manifest["protected"]
    saved = db.with_name(DB + ".pre_v3.bak")
    if not saved.exists():
        restore(snapshot_dir, saved)
    elif checksum(saved) != manifest["sha256"]:
        raise FileExistsError("A different rollback backup already exists. It will be preserved.")
    with closing(connect(db)) as c:
        verify(c, expected)
        install(c, db)
        recovered = recover_expired(c, owner)
    imported = import_reports(db, evidence, strict=True)
    refresh(exe, db)
    verified = audit(db, expected)
    return dict(binary=checksum(exe), snapshot=str(snapshot_dir), checksum=manifest["sha256"],
                recovered=recovered, imported=imported, **verified)


def prepare(target, *, source=SOURCE, binary=CANDIDATE, full=True):
    """Rehearse with the actual client, receipts, and SQLite sidecars."""
    target = target.resolve()
    source = source.resolve(strict=True)
    if target.is_relative_to(source) or target.exists():
        raise FileExistsError(target)
    live = source / "data" / DB
    engine = engine_digest()
    worker = legacy_bundle.pin(APP, ARCHIVE, checksum(source / EXE))
    with worker_lock(live) as owner:
        if not owner:
            raise BlockingIOError("Analysis worker is busy")
        snapshot_dir = backup(live, ARCHIVE)
        original = fresh_copy(source / EXE, snapshot_dir / EXE)
        clone_data(source / "data", target / "data", full=full)
        exe = fresh_copy(binary, target / EXE)
        db = target / "data" / DB
        with worker_lock(db) as second:
            if not second:
                raise BlockingIOError("Rehearsal has an active worker")
            result = build(db, exe, (target if full else source) / "data/scouting-evidence",
                           snapshot_dir, second)
        if engine_digest() != engine:
            raise ValueError("Worker changed during rehearsal")
        result.update(original=checksum(original), source=str(source), complete_copy=full,
                      legacy_worker=worker, engine=engine)
        save(target / RECEIPT, result)
        return result


def upgrade(rehearsal, *, source=SOURCE):
    """Pin current state and switch the binary last. Retry from a durable intent.

    A restart after a power loss or a game launch uses the very same original
    backup. It never restores the old library over new edits. An unrecognized
    binary, rehearsal, or changed protected table stops the switch.
    """
    source = source.resolve(strict=True)
    rehearsal = rehearsal.resolve(strict=True)
    result = read(rehearsal / RECEIPT)
    exe = source / EXE
    candidate = rehearsal / EXE
    db = source / "data" / DB
    intent = source / "engine-v3-upgrade.json"
    if (str(source) != result["source"] or checksum(candidate) != result["binary"]
            or source == SOURCE.resolve() and not result.get("complete_copy")):
        raise ValueError("A full rehearsal on this exact installation is required")
    if (source / RECEIPT).is_file():
        prior = read(source / RECEIPT)
        if prior["binary"] == checksum(exe) == result["binary"] and prior["original"] == result["original"]:
            return prior
        raise ValueError("Another release is already installed")
    old = Path(result["snapshot"]).resolve(strict=True)
    if old.parent != ARCHIVE.resolve() or checksum(old / EXE) != result["original"]:
        raise ValueError("Unverified rehearsal backup")
    if result.get("engine") != engine_digest():
        raise ValueError("The engine changed after rehearsal")
    runtime = result["legacy_worker"]
    legacy_bundle.verify(ARCHIVE, runtime)
    require_closed()
    with worker_lock(db) as owner:
        if not owner:
            raise BlockingIOError("Analysis worker is busy")
        with closing(connect(db, read_only=True)) as c:
            verify(c, read(old / "manifest.json")["protected"])
        if intent.exists():
            record = read(intent)
            if (record.get("source") != str(source) or record.get("rehearsal") != str(rehearsal)
                    or record.get("original") != result["original"] or record.get("binary") != result["binary"]):
                raise ValueError("A different upgrade is awaiting recovery")
            snap = Path(record["snapshot"]).resolve(strict=True)
            if snap.parent != ARCHIVE.resolve() or checksum(snap / EXE) != result["original"]:
                raise ValueError("Interrupted upgrade has an unverified backup")
        else:
            if checksum(exe) != result["original"]:
                raise ValueError("The live executable changed")
            snap = backup(db, ARCHIVE)
            if checksum(fresh_copy(exe, snap / EXE)) != result["original"]:
                raise ValueError("Pinned binary changed")
            save(intent, dict(source=str(source), rehearsal=str(rehearsal), snapshot=str(snap),
                              original=result["original"], binary=result["binary"]))
        incoming = source / ("pending-" + snap.name + ".exe")
        receipt = snap / "installed.json"
        if checksum(exe) == result["binary"] and receipt.is_file():
            installed = read(receipt)
            if installed["binary"] != result["binary"] or installed["snapshot"] != str(snap):
                raise ValueError("Mismatched installation receipt")
            audit(db, read(snap / "manifest.json")["protected"])
        else:
            if checksum(exe) != result["original"]:
                raise ValueError("The installed binary changed during the upgrade")
            if not incoming.exists():
                fresh_copy(candidate, incoming)
            if incoming.is_symlink() or checksum(incoming) != result["binary"]:
                raise ValueError("Staged executable changed")
            installed = build(db, incoming, source / "data/scouting-evidence", snap, owner)
            if installed["counts"]["video_active"] < result["counts"]["video_active"]:
                raise ValueError("Fewer verified reports than during rehearsal")
            installed.update(original=result["original"], source=str(source), rehearsal=str(rehearsal),
                             legacy_worker=runtime, engine=result["engine"])
            if not receipt.exists():
                save(receipt, installed)
            require_closed()
            if (engine_digest() != result["engine"] or checksum(incoming) != result["binary"]
                    or checksum(exe) != result["original"]):
                raise ValueError("Engine or application changed during the upgrade")
            os.replace(incoming, exe)
        save(source / RECEIPT, installed)
        return installed


def rollback(source, target):
    """Fork current state for the old binary. Do not lose edits made since the upgrade."""
    source = source.resolve(strict=True)
    target = target.resolve()
    result = read(source / RECEIPT)
    snapshot = Path(result["snapshot"])
    pinned = snapshot / EXE
    if not snapshot.resolve().is_relative_to(ARCHIVE.resolve()) or checksum(pinned) != result["original"]:
        raise ValueError("Pinned client checksum failed")
    if target.exists() or target.is_relative_to(source):
        raise FileExistsError(target)
    db = source / "data" / DB
    with worker_lock(db) as owner:
        if not owner:
            raise BlockingIOError("Analysis worker is busy")
        with closing(connect(db, read_only=True)) as c:
            expected = protected(c)
            if c.execute("SELECT 1 FROM studio_video_jobs WHERE state='PROCESSING'").fetchone():
                raise BlockingIOError("Recover the interrupted analysis before rolling back")
        bundle = result.get("legacy_worker") or legacy_bundle.pin(APP, ARCHIVE, result["original"])
        restored = legacy_bundle.verify(ARCHIVE, bundle, destination=target)
        client = target / "siege-studio/dist"
        clone_data(source / "data", client / "data", full=True)
        copy = client / "data" / DB
        with closing(connect(copy, read_only=True)) as c:
            check(c)
            verify(c, expected)
            rows = c.execute("SELECT * FROM identity_holds ORDER BY id").fetchall()
            definition = c.execute("SELECT sql FROM sqlite_master WHERE name='identity_holds'").fetchone()[0]
            if rows:
                # The older client also looks for holds in this sidecar.
                book = copy.parent / "scouting-dossiers/identity-holds.sqlite"
                book.parent.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(book)) as old, write(old):
                    if not old.execute("SELECT 1 FROM sqlite_master WHERE name='identity_holds'").fetchone():
                        old.execute(definition)
                    prior = old.execute("SELECT * FROM identity_holds ORDER BY id").fetchall()
                    if rows[:len(prior)] != prior:
                        raise ValueError("Conflicting withdrawal history")
                    old.executemany("INSERT INTO identity_holds VALUES(?,?,?,?,?,?,?,?,?,?)", rows[len(prior):])
            with closing(connect(db, read_only=True)) as active:
                verify(active, expected)
        for directory in ("runs", "cache"):
            for folder in (source, Path(result["source"])):
                contents = folder / directory
                if contents.is_dir() and contents.resolve() == contents.absolute():
                    clone_data(contents, client / directory, full=True)
                    break
        exe = fresh_copy(pinned, client / EXE)
        report = dict(client=checksum(exe), client_path=str(exe), protected=expected, origin=str(source),
                      holds=len(rows), worker_files=restored, worker_sha=bundle["sha256"])
        save(target / "rollback.json", report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    rehearsal = sub.add_parser("prepare")
    rehearsal.add_argument("target", type=Path)
    rehearsal.add_argument("--source", default=SOURCE, type=Path)
    rehearsal.add_argument("--compact-test", action="store_true", help="Skip old caches on a test copy")
    install_cli = sub.add_parser("upgrade")
    install_cli.add_argument("rehearsal", type=Path)
    fork = sub.add_parser("rollback")
    fork.add_argument("source", type=Path)
    fork.add_argument("target", type=Path)
    verify_cli = sub.add_parser("verify")
    verify_cli.add_argument("source", type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        result = prepare(args.target, source=args.source, full=not args.compact_test)
    elif args.action == "upgrade":
        result = upgrade(args.rehearsal)
    elif args.action == "rollback":
        result = rollback(args.source, args.target)
        result["protected"] = {k:v["rows"] for k,v in result["protected"].items()}
    else:
        info = read(args.source / RECEIPT)
        if checksum(args.source / EXE) != info["binary"]:
            raise ValueError("Build changed since installation")
        saved = args.source / "data" / (DB + ".pre_v3.bak")
        if checksum(saved) != info["checksum"]:
            raise ValueError("Pre-upgrade backup changed")
        result = audit(args.source / "data" / DB, {})
        if info.get("legacy_worker"):
            result["rollback_files"] = legacy_bundle.verify(ARCHIVE, info["legacy_worker"])
        result["engine_matches"] = info.get("engine") == engine_digest()
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
