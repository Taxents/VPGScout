"""Recheck immutable v2 badge measurements against the original camera geometry.

This reader is optional for migration. If the bound sensor archive is absent,
production uses only the original report with verified file digests.
"""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import gzip
import io
import json
import math
import re
import zlib

import numpy as np

from siege_engine.tracking.timeline import SCALE
from .attribution import Cue, report_cues, tracklets


def _digest(obj):
    # v2 encoded non-ASCII names with JSON escapes. Preserve its exact digest.
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _check(condition):
    if not condition:
        raise ValueError("Unbound or invalid archived recognition record")


def _manifest(root):
    key = (root / "active.txt").read_text(encoding="ascii")
    _check(re.fullmatch("[a-f0-9]{64}", key))
    folder = root / key
    raw = (folder / "manifest.json").read_bytes()
    _check(len(raw) < 1_000_000)
    manifest = json.loads(raw)
    _check(_digest(manifest["spec"]) == key)
    return folder, manifest


def _blocks(folder, manifest, count):
    end = count // 6 * 6
    _check(set(manifest["blocks"]) == {str(a) for a in range(0, end, 360)})
    for a in range(0, end, 360):
        b = min(a + 360, end)
        path = folder / f"{a:06d}.json.gz"
        _check(path.stat().st_size <= 16 << 20)
        raw = path.read_bytes()
        _check(sha256(raw).hexdigest() == manifest["blocks"][str(a)])
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            block = stream.read((32 << 20) + 1)
        _check(len(block) <= 32 << 20)
        doc = json.loads(block)
        _check(doc["index"] == [folder.name, a, b])
        yield a, b, doc


def _board(root, key, source):
    """The caption pass records the independently clocked panel digest."""
    _check(re.fullmatch("[a-f0-9]{64}", key))
    folder = root.parent.parent / "scouting-instruments" / root.name
    paths = [p for p in folder.iterdir() if re.fullmatch("[a-f0-9]{64}", p.name)
             and (p / "active.txt").is_file() and (p / "active.txt").read_text(encoding="ascii") == key]
    _check(len(paths) == 1)
    path = paths[0] / (key + ".json.gz")
    _check(path.stat().st_size <= 16 << 20)
    with gzip.open(path, "rb") as stream:
        raw = stream.read((32 << 20) + 1)
    # This file was originally gzip-compressed directly from canonical JSON.
    _check(len(raw) <= 32 << 20 and sha256(raw).hexdigest() == key)
    panel = json.loads(raw)
    _check(panel["source"] == source and panel["version"] == paths[0].name
           and len(panel["rows"]) == source["count"] // 6 * 6
           and all(row["t"] == i for i, row in enumerate(panel["rows"])))


def _roster(ctx):
    """Match the original provider order, including the official fixture side."""
    rows = sorted(ctx["roster"], key=lambda p: (p[2], p[5] if p[5] is not None else -1, p[0]))
    return [dict(uid=p[0], name=p[1], role=p[4], idx=p[5], formation=p[6], side=ctx["teams"].index(p[2]))
            for p in rows]


def _hits(folder, ctx, data):
    name = data["nameplates"]
    checksum = name["text_diagnostic"]["source"]
    source = dict(vod=str(data["vod"]), fixture=ctx["mid"], start=data["start"], fps=6, count=len(data["frames"]))
    _check(data["id"] == ctx["mid"] and data["fps"] == 6 and source["vod"].isdecimal()
           and 0 <= source["start"] < 864000 and name.get("complete") and source["vod"].isascii())
    root = Path(folder).parent.parent / "scouting-signals" / _digest(source)
    raw, manifest = _manifest(root)
    spec = manifest["spec"]
    _check(_digest(manifest) == checksum and spec["source"] == source and spec["schema"] == 1
           and spec["lineup"] == _digest(_roster(ctx)))
    participants = {p[0] for p in ctx["roster"]}
    found = []

    def add(hit, a, b):
        _check(type(hit["tick"]) is int and a <= hit["tick"] < b and type(hit["conflict"]) is bool
               and 0 <= hit["x"] < 960 and 0 <= hit["y"] < 540 and 0 <= hit["q"] <= 1
               and all(hit[k] is None or (type(hit[k]) is int and hit[k] in participants)
                       for k in ("exact", "candidate")))
        if hit["exact"] is not None:
            _check(hit["q"] >= .8)
        if hit["exact"] is not None or hit["candidate"] is not None or hit["conflict"]:
            found.append({k: hit[k] for k in ("tick", "x", "y", "exact", "candidate", "conflict", "q")})

    marks = set()
    for a, b, doc in _blocks(raw, manifest, source["count"]):
        for hit in doc["focus"]:
            add(hit, a, b)
        for t, _, colour, q, x, y in doc["marks"]:
            _check(type(t) is int and a <= t < b and 0 <= q <= 1 and 0 <= x < 960 and 0 <= y < 540)
            marks.add((t, colour, x, y))
    captions = root / "labels" / checksum
    label_sha = None
    if (captions / "active.txt").is_file() and name.get("caption_measurements"):
        linked, label = _manifest(captions)
        _check(label["spec"]["signals"] == checksum and label["spec"]["table"] == spec["table"])
        _board(root, label["spec"]["board"], source)
        count = 0
        for a, b, doc in _blocks(linked, label, source["count"]):
            for hit in doc["readings"]:
                count += 1
                _check(hit["kind"] in ("caption", "platform")
                       and (hit["tick"], hit["colour"], hit["x"], hit["y"] + 10) in marks)
                if hit["kind"] == "platform":
                    add(hit, a, b)
        shirts = root / "shirt-text" / checksum
        if count < name["caption_measurements"] and (shirts / "active.txt").is_file():
            linked, shirt = _manifest(shirts)
            _check(shirt["spec"]["signals"] == checksum and shirt["spec"]["table"] == spec["table"])
            # This sparse pass only records shirt names. They can count toward
            # the old report's input total but can never supply an exact badge.
            for a, b, doc in _blocks(linked, shirt, source["count"]):
                for hit in doc["readings"]:
                    _check(hit["kind"] == "caption" and type(hit["tick"]) is int and a <= hit["tick"] < b)
                    count += 1
        _check(count == name["caption_measurements"])
        label_sha = _digest(label)
    return found, dict(signals=checksum, platform=label_sha)


def _screen(track, data, ticks):
    """Project the original measured feet and a fixed 1.8m reference height.

    Archived camera observations used the pre-refinement transform. A later
    smoothed pose can move a shirt onto a different body. Use the same
    inverse for each actual camera measurement that produced its feet.
    """
    from siege_ai_v2.scouting_contacts import body_pixels, boundary
    from siege_engine.tracking.timeline import CAMERA
    frames, model = data["frames"], data["projection_model"]
    n = len(frames)
    _check(np.array_equal(track.pts, np.arange(n)) and track.meta["match_id"] == data["id"]
           and track.meta.get("clock") == "legacy_grid" and track.meta["timebase"] == [1, 6]
           and track.meta["vod"] == str(data["vod"])
           and track.meta["start_us"] == round(data["start"] * 1_000_000))
    xy = np.full((n, 22, 2), np.nan, np.float32)
    scale = np.full((n, 22), np.nan, np.float32)
    good = np.zeros(n, bool)
    for t in ticks:
        _check(0 <= t < n)
        f = frames[t]
        if (boundary(f) or f.get("cut") or f.get("supplemental_pose") or not f.get("camera_pose")
                or not all(len(f.get(k, ())) == 11 for k in ("team", "other"))):
            continue
        xy[t] = body_pixels(f, model)
        scale[t] = f["camera_pose"][2]
        if f.get("transform"):
            scale[t, track.source[t, :22] == CAMERA] = f["transform"][0]
        good[t] = True
    sine = np.clip(model["ratio"] * SCALE[0] / SCALE[1], .1, .95)
    height = (1 + model["lens"] * (xy[:, :, 1] - 270)) * math.sqrt(1 - sine**2) / (scale * SCALE[0])
    return xy, height, good


def _isolated(track, screen, hits, roster, blocked):
    """A read must fit one visible, measured body before checking its side."""
    xy, height, good = screen
    good = good & ~track.blocked & ~track.boundaries & np.isfinite(track.camera).all(1) & (track.camera[:, 3] <= 1.45)
    direct = track.direct
    groups = tracklets(track)
    by_image = defaultdict(list)
    for h in hits:
        by_image[h["tick"]].append(h)
    conflicts, positions = set(), defaultdict(set)
    points = {}
    for tick, rows in by_image.items():
        if not good[tick]:
            continue
        for h in rows:
            uid = h["exact"]
            if (not uid or uid not in roster or roster[uid].get("withheld")
                    or h["conflict"] or h["candidate"] not in (None, uid)
                    or h["q"] < .8 or (h["candidate"] is None and h["q"] < .9)):
                continue
            if any((other["conflict"] or other["exact"] not in (None, uid)
                    or other["candidate"] not in (None, uid))
                   and abs(other["x"] - h["x"]) <= 14 and abs(other["y"] - h["y"]) <= 14
                   for other in rows):
                continue
            delta = xy[tick] - [h["x"], h["y"]]
            error = np.hypot(1.35 * delta[:, 0], delta[:, 1] - 19 - 1.8 * height[tick])
            if not np.isfinite(error).all():
                continue
            a, b = np.argsort(error)[:2]
            j = int(a)
            if (error[a] > 10 or error[b] < error[a] + 11 or not direct[tick, j]
                    or groups[tick, j] < 0 or (tick, j) in blocked):
                continue
            fragment = int(groups[tick, j])
            positions[tick, uid].add(j)
            positions[tick, "slot", j].add(uid)
            if roster[uid]["side"] != j // 11:
                conflicts.add((fragment, uid))
                continue
            key = tick, j, uid
            # Badge and pointer-adjacent OCR can share the same source pixels.
            points[key] = max(points.get(key, 0.), h["q"])
    return groups, [(t, j, uid, q) for (t, j, uid), q in points.items()
                    if (int(groups[t, j]), uid) not in conflicts
                    and len(positions[t, uid]) == len(positions[t, "slot", j]) == 1]


def _bracket(track, groups, points, existing):
    """Limit a new account to repeated independent frames and unbroken local motion."""
    owners, positions = defaultdict(set), defaultdict(set)
    for c in existing:
        if 0 <= c.tick < len(groups) and 0 <= c.slot < 22:
            owners[c.tick, c.slot].add(c.uid)
            positions[c.tick, c.uid].add(c.slot)
    clusters = defaultdict(dict)
    for t, j, uid, q in points:
        clusters[int(groups[t, j]), j, uid][t] = q
    direct = track.direct
    for (fragment, j, uid), times in clusters.items():
        episodes = []
        for tick in sorted(times):
            if not episodes or tick - episodes[-1][-1] > 6:
                episodes.append([])
            episodes[-1].append(tick)
        for ticks in episodes:
            if len(ticks) < 3 or ticks[-1] - ticks[0] < 3:
                continue
            a, b = ticks[0], ticks[-1] + 1
            if (not direct[a:b, j].all() or track.blocked[a:b].any()
                    or np.any(groups[a:b, j] != fragment) or fragment < 0
                    or any(owners[t, j] - {uid} or positions[t, uid] - {j} for t in range(a, b))):
                continue
            aside = slice((j // 11) * 11, (j // 11 + 1) * 11)
            distance = np.linalg.norm(track.xy[a:b, aside] - track.xy[a:b, j, None], axis=-1)
            distance[:, j % 11] = np.inf
            if np.any(distance < 1.8):
                continue
            for t in ticks:
                yield Cue(j, uid, t, "archived_badge", round(.94 * times[t], 4), False, between_labels=True)


def _leads(track, data, groups, roster, existing):
    """Reuse only held-out, uniquely identifiable and locally witnessed markers."""
    name = data["nameplates"]
    if not name.get("complete"):
        return
    blocked = {(t, j) for j, ticks in name.get("blocked_ticks", ()) for t in ticks}
    active = track.direct & (~track.blocked)[:, None]
    frames = data.get("frames")
    colour_users, user_colours = defaultdict(set), defaultdict(set)
    proposals = name.get("controller_leads", ())
    for row in proposals:
        colour_users[row["colour"]].add(row["uid"])
        user_colours[row["uid"]].add(row["colour"])
    active_users, active_slots = defaultdict(set), defaultdict(set)
    anchors = defaultdict(list)
    for cue in existing:
        if not 0 <= cue.tick < len(groups):
            continue
        active_users[cue.tick, cue.slot].add(cue.uid)
        active_slots[cue.tick, cue.uid].add(cue.slot)
        if cue.direct and cue.kind == "handle" and active[cue.tick, cue.slot]:
            fragment = int(groups[cue.tick, cue.slot])
            if fragment >= 0:
                anchors[fragment, cue.uid].append(cue.tick)
    for row in proposals:
        uid, j, colour = row["uid"], row["slot"], row["colour"]
        checks = name.get("comparison", {}).get(str(uid), {})
        if (not 0 <= j < 22 or uid not in roster or roster[uid]["side"] != j // 11
                or roster[uid].get("withheld") or roster[uid]["role"] == "GK"
                or not 4 <= colour <= 14 or len(colour_users[colour]) != 1
                or len(user_colours[uid]) != 1 or checks.get("agreed", 0) < 3
                or checks.get("disagreed") or row.get("conflict") or row.get("withdrawn")):
            continue
        a, b = row["start"], row["end"]
        train = set(row.get("training", ()))
        ticks = sorted(set(row.get("ticks", ())))
        if (not 0 <= a < b <= len(groups) or len(ticks) < max(4, .70 * (b-a)) or ticks[0] != a
                or ticks[-1] != b - 1 or len(train) < 5 or len({t // 60 for t in train}) < 3
                or any(not 0 <= t < len(groups) or a-60 <= t < b+60 for t in train)):
            continue
        fragment = int(groups[a, j])
        if (fragment < 0 or np.any(groups[a:b, j] != fragment) or not active[a:b, j].all()
                or any(active_users[t, j] - {uid} or active_slots[t, uid] - {j}
                       or (t, j) in blocked for t in range(a, b))):
            continue
        confirmed = anchors.get((fragment, uid), ())
        if len(confirmed) < 2:
            continue
        for t in ticks:
            if frames is not None and frames[t].get("supplemental_pose"):
                continue
            if any(abs(q-t) <= 30 for q in confirmed):
                yield Cue(j, uid, t, "verified_marker", .77, False)


def archived_cues(folder, ctx, data, track, roster, summary):
    """Recover measurements without permitting another fixture or clock to fill a gap.

    The caller first authenticates the original report. Additional sensor files
    are optional. A missing or damaged sidecar cannot invalidate untouched
    report observations or give a fallback estimate independent authority.
    """
    base = list(report_cues(summary, data))
    name = data.get("nameplates") or {}
    diagnostic = dict(report=len(base), badges=0, markers=0)
    if (not name.get("complete") or name.get("orientation") != summary.get("orientation")
            or summary.get("orientation") not in (0, 1) or len(roster) != 22):
        return base, dict(diagnostic, status="no_bound_sensor_input")
    withheld = {int(uid) for uid, p in summary["players"].items() if p.get("withdrawn")}
    withheld.update(int(uid) for uid in name.get("withdrawn", ()))
    eligible = {u: p for u, p in roster.items() if u not in withheld and not p.get("withheld")}
    blocked = {(t, j) for j, ticks in name.get("blocked_ticks", ()) for t in ticks}
    try:
        hits, proof = _hits(folder, ctx, data)
        screen = _screen(track, data, {h["tick"] for h in hits if h["exact"]})
        groups, points = _isolated(track, screen, hits, eligible, blocked)
        additional = list(_bracket(track, groups, points, base))
        markers = list(_leads(track, data, groups, eligible, base))
    except FileNotFoundError:
        return base, dict(diagnostic, status="sensor_files_unavailable")
    except (OSError, EOFError, zlib.error, KeyError, ValueError, TypeError, IndexError,
            AttributeError, ArithmeticError, RecursionError):
        return base, dict(diagnostic, status="sensor_binding_refused")
    witnessed = {(c.tick, c.slot, c.uid) for c in base}
    additions = []
    for c in additional + markers:
        key = c.tick, c.slot, c.uid
        if key in witnessed:
            continue
        additions.append(c)
        witnessed.add(key)
        diagnostic["markers" if c.kind == "verified_marker" else "badges"] += 1
    return base + additions, dict(diagnostic, status="verified", **proof)
