"""Freeze a date block and source-time draws before testing the candidate.

The independent steward supplies provider identities and half boundaries. No
event, rating, camera-acceptance flag, live mask or model confidence selects
the primary sample. The database is opened read-only by the command wrapper.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone

from siege_engine.store import context, digest, table
from siege_engine.vpg.taxonomy import norm_pos_group

from .clubs import Clubs, normalized
from .protocol import (CUTOFF, MAX_PER_HALF, MAX_WINDOWS, RULE_HASH, VERSION, WINDOW_MS,
                       fields, positive, require, seal, sequence, sha, timestamp, token, unique, utc)


def _identity(value):
    return normalized(token(value))


def fixture_block(db, start, stop):
    """Include every scheduled fixture in the frozen UTC block, even forfeits."""
    return [dict(zip(("match_id", "kickoff_utc", "stage", "forfeit", "league", "season",
                      "a", "b", "slug_a", "slug_b"), row))
            for row in db.execute("""SELECT f.match_id,f.kickoff_utc,f.status,f.is_forfeit,
                f.league_slug,f.season,f.home_team,f.away_team,f.home_slug,f.away_slug FROM fixtures f
                WHERE julianday(f.kickoff_utc)>=julianday(?) AND julianday(f.kickoff_utc)<julianday(?)
                ORDER BY f.match_id""", (start, stop))]


def _channels(db):
    result = defaultdict(set)
    for vod, login in db.execute("""SELECT cast(json_extract(j.value,'$.id') AS TEXT),v.login
             FROM vod_catalogue v, json_each(CASE WHEN json_valid(v.payload) THEN v.payload
             ELSE '[]' END) j WHERE j.type='object' AND json_extract(j.value,'$.id') IS NOT NULL"""):
        result[vod].add(_identity(login))
    if table(db, "vod_source_history"):
        for vod, login in db.execute("""SELECT vod_id,channel FROM vod_source_history
                WHERE state='confirmed' AND trim(channel)<>''"""):
            result[str(vod)].add(_identity(login))
    return result


def _known_sources(db, start):
    seen = set(db.execute("""SELECT DISTINCT r.match_id,r.source_key,r.source_revision
        FROM match_video_runs r LEFT JOIN fixtures f USING(match_id)
        WHERE f.kickoff_utc IS NULL OR julianday(f.kickoff_utc)<julianday(?)""", (start,)))
    # Older, positively verified original recordings may have no admitted
    # v3 run or content hash. Their stable VOD, owner and clubs still count.
    if table(db, "vod_source_history"):
        pairs = {(mid, key) for mid, key, _ in seen}
        for mid, key in db.execute("""SELECT DISTINCT match_id,vod_id FROM vod_source_history
                WHERE state='confirmed' AND julianday(kickoff_utc)<julianday(?)""", (start,)):
            if (mid, str(key)) not in pairs:
                seen.add((mid, str(key), None))
    return seen


def inventory(db):
    """Summary only. Future-dated 'complete' rows never become test evidence."""
    now = datetime.now(timezone.utc)
    population = fixture_block(db, CUTOFF.isoformat(), now.isoformat())
    ok = 0
    played = [row for row in population if row["stage"] == "complete" and row["forfeit"] == 0]
    for row in played:
        try:
            context(db, row["match_id"])
        except ValueError:
            continue
        ok += 1
    historical, new = set(), set()
    for mid, date in db.execute("""SELECT DISTINCT r.match_id,f.kickoff_utc
            FROM match_video_runs r LEFT JOIN fixtures f USING(match_id)"""):
        (new if date and CUTOFF <= utc(date) < now else historical).add(mid)
    known = _known_sources(db, CUTOFF.isoformat())
    old_mids = {r[0] for r in known}
    old_slugs = {s for mid, home, away in db.execute("SELECT match_id,home_slug,away_slug FROM fixtures")
                 if mid in old_mids for s in (home, away)}
    return dict(block_start_utc=CUTOFF.isoformat(), as_of_utc=now.isoformat(),
                scheduled=len(population), completed=sum(r["stage"] == "complete" for r in population),
                played=len(played), verified_11v11=ok, historical_or_ineligible_run_fixtures=len(historical),
                known_development_fixtures=len(old_mids),
                development_clubs=Clubs(db, CUTOFF.isoformat()).summary(old_slugs),
                already_processed_later_fixtures=len(new))


def draft(db, start, stop, algorithm):
    """Unconfirmed private skeleton. Unknowns must be verified by the independent steward."""
    require(CUTOFF <= utc(start) < utc(stop), "Invalid held-out block")
    population = fixture_block(db, start, stop)
    catalogue = _channels(db)
    development, slugs = [], set()
    for mid, key, revision in sorted(_known_sources(db, start)):
        home, away = db.execute("SELECT home_slug,away_slug FROM fixtures WHERE match_id=?",
                                (mid,)).fetchone() or (None, None)
        names = catalogue[key]
        development.append(dict(match_id=mid, source_key=key, source_sha=revision,
                                channel=next(iter(names)) if len(names) == 1 else None, channel_id=None))
        slugs.update([home, away])
    unavailable = []
    for row in population:
        if row["stage"] == "complete" and row["forfeit"] == 0:
            unavailable.append(dict(match_id=row["match_id"], reason=None))
            slugs.update([row["slug_a"], row["slug_b"]])
    clubs = {k.casefold(): v for k, v in db.execute("SELECT team_slug,vpg_team_id FROM studio_club_ids")}
    mappings = [dict(team_slug=k, vpg_team_id=clubs[k])
                for k in sorted({s.casefold() for s in slugs if s}) if k in clubs]
    return dict(version=VERSION, start_utc=start, stop_utc=stop, trained_until_utc=CUTOFF.isoformat(),
                algorithm=algorithm, complete_inventory=False, sources_verified=False, club_ids=mappings,
                development=development, views=[], unavailable=unavailable, tactical_sha=None, vpg_only_sha=None)


def _clubs(row):
    ids = {token(row["club_a"]), token(row["club_b"])}
    slugs = {_identity(row["slug_a"]), _identity(row["slug_b"])}
    names = {_identity(row["a"]), _identity(row["b"])}
    require(len(ids) == len(slugs) == len(names) == 2, "Fixture has conflicting clubs")
    return ids, slugs, names


def _check_owner(view, catalogue, owners):
    channel = _identity(view["channel"])
    owner = _identity(view["channel_id"])
    key = token(view["source_key"])
    require(not catalogue.get(key) or catalogue[key] == {channel}, "Channel conflicts with VOD catalogue")
    require(owners.setdefault(key, (owner, channel)) == (owner, channel),
            "Multiple owners for a single source")
    return key, channel, owner


def _development(db, plan, catalogue, owners, index):
    known = _known_sources(db, plan["start_utc"])
    entries = unique(plan["development"], lambda x: (x["match_id"], x["source_key"], x["source_sha"]))
    require(entries and known.issubset(entries), "Development inventory omits prior candidate runs")
    seen = defaultdict(set)
    for (mid, key, fingerprint), row in entries.items():
        fields(row, "match_id", "source_key", "channel", "channel_id", "source_sha")
        key, channel, owner = _check_owner(row, catalogue, owners)
        seen["sources"].add(key)
        seen["channels"].add(channel)
        seen["owners"].add(owner)
        if fingerprint is not None:
            seen["hashes"].add(sha(fingerprint))
        else:
            require((mid, key, None) in known and key.isdecimal(), "Missing development fingerprint")
        seen["fixtures"].add(positive(mid))
    for mid in sorted(seen["fixtures"]):
        row = db.execute("""SELECT kickoff_utc,home_team,away_team,home_slug,away_slug,
            season,league_slug FROM fixtures WHERE match_id=?""", (mid,)).fetchone()
        require(row and utc(row[0]) < utc(plan["start_utc"]), "Development fixture is unverifiable or held out")
        details = dict(zip(("a", "b", "slug_a", "slug_b", "season", "league"), row[1:]))
        index.bind(details)
        require(details["club_a"] and details["club_b"], "Ambiguous development club identity")
        clubs = _clubs(details)
        for key, values in zip(("clubs", "slugs", "names"), clubs):
            seen[key].update(values)
    return seen


def _view(view, catalogue, owners, seen, booked):
    fields(view, "match_id", "source_key", "source_type", "source_sha", "channel", "channel_id",
           "camera", "halves_ms", "stress_ms")
    key, channel, owner = _check_owner(view, catalogue, owners)
    require(view["source_type"] in {"twitch_vod", "local_file"}, "Unexpected recording type")
    if view["source_type"] == "local_file":
        require(sha(view["source_sha"]) == key, "Local source must be content-addressed")
    else:
        require(key.isascii() and key.isdecimal() and not key.startswith("0"), "Invalid Twitch id")
        if view["source_sha"] is not None:
            sha(view["source_sha"])
    token(view["camera"])
    halves = sequence(view["halves_ms"])
    require(len(halves) == 2, "Both independently checked half ranges are required")
    prev = 0
    for interval in halves:
        require(type(interval) is list and len(interval) == 2, "Expected half [start_ms,end_ms]")
        a, b = interval
        require(type(a) is int and type(b) is int and prev <= a < b and WINDOW_MS <= b - a <= 1800_000,
                "Invalid or overlapping half ranges")
        prev = b
        for label in {key, view["source_sha"]} - {None}:
            require(all(b <= start or a >= end for start, end in booked[label]),
                    "Overlapping source or duplicate footage")
            booked[label].append((a, b))
    for stress in sequence(view["stress_ms"]):
        fields(stress, "at_ms", "reason")
        token(stress["reason"])
        at = stress["at_ms"]
        require(type(at) is int and halves[0][0] <= at <= halves[1][1] - WINDOW_MS,
                "Stress interval outside the fixture")
    return (key in seen["sources"] or channel in seen["channels"] or owner in seen["owners"]
            or view["source_sha"] in seen["hashes"])


def _roster(ctx, row):
    accounts = []
    for p in ctx["roster"]:
        accounts.append(dict(uid=p[0], team="A" if p[3] == row["slug_a"] else "B",
                             role=norm_pos_group(p[4]) or None))
    return dict(match_id=ctx["mid"], roster_sha=ctx["sha"], roster=accounts,
                league=ctx["league"], season=ctx["season"], clubs=[row["club_a"], row["club_b"]])


def draw(eligible):
    """Equal rounds over both halves and all fixtures, with a pre-fixed random phase."""
    streams = []
    for view in eligible:
        mid = view["match_id"]
        for half, (start, end) in enumerate(view["halves_ms"], 1):
            seed = [RULE_HASH, mid, view["source_key"], half]
            phase = int(digest(seed)[:8], 16) % min(WINDOW_MS, end - start - WINDOW_MS + 1)
            slots = list(range(start + phase, end - WINDOW_MS + 1, WINDOW_MS))
            slots.sort(key=lambda t: digest([*seed, t]))
            streams.append((digest(seed), mid, half, slots[:MAX_PER_HALF]))
    draws = []
    # Never sample only one half of a fixture in the first round.
    regular = sorted(streams, key=lambda x: (digest([RULE_HASH, x[1]]), x[2]))
    for round_index in range(MAX_PER_HALF):
        pairs = defaultdict(list)
        for _, mid, half, slots in regular:
            if len(slots) > round_index:
                pairs[mid].append(dict(match_id=mid, half=half, start_ms=slots[round_index], sample="rate"))
        for mid in sorted(pairs, key=lambda m: digest([RULE_HASH, round_index, m])):
            if len(draws) < MAX_WINDOWS and len(pairs[mid]) == 2:
                draws.extend(pairs[mid])
    # Never remove a representative draw to accommodate a stress request.
    primary = {row["match_id"] for row in draws}
    for view in eligible:
        if view["match_id"] not in primary:
            continue
        for stress in view["stress_ms"]:
            at = stress["at_ms"]
            if any(w["match_id"] == view["match_id"] and abs(w["start_ms"] - at) < WINDOW_MS
                   for w in draws):
                continue
            half = next((h for h, (a, b) in enumerate(view["halves_ms"], 1) if a <= at < b), 0)
            draws.append(dict(match_id=view["match_id"], half=half, start_ms=at,
                              sample="stress", reason=stress["reason"]))
    return draws


def register(db, plan, engine_sha, *, recheck=False):
    """Build the immutable private registration. Never open review files here."""
    fields(plan, "version", "start_utc", "stop_utc", "trained_until_utc", "algorithm", "development", "club_ids",
           "complete_inventory", "sources_verified", "views", "unavailable", "tactical_sha", "vpg_only_sha")
    start, stop = utc(plan["start_utc"]), utc(plan["stop_utc"])
    require(plan["version"] == VERSION and CUTOFF <= start < stop <= datetime.now(timezone.utc),
            "The complete test block must be elapsed and after 14 December 2026 UTC")
    require(utc(plan["trained_until_utc"]) <= CUTOFF, "Training reaches into the holdout")
    require(plan["complete_inventory"] is True and plan["sources_verified"] is True,
            "Independent source and development inventory verification is required")
    for item in ("tactical_sha", "vpg_only_sha"):
        if plan[item] is not None:
            sha(plan[item])
    require(not plan["tactical_sha"] or plan["tactical_sha"] != plan["vpg_only_sha"],
            "Baseline and video candidate cannot be the same artifact")
    token(plan["algorithm"])
    owners, booked = {}, defaultdict(list)
    catalogue = _channels(db)
    mappings = unique(plan["club_ids"], lambda r: _identity(r["team_slug"]))
    for entry in mappings.values():
        fields(entry, "team_slug", "vpg_team_id")
    club_ids = {k: positive(r["vpg_team_id"]) for k, r in mappings.items()}
    index = Clubs(db, plan["stop_utc"], club_ids)
    dev = _development(db, plan, catalogue, owners, index)
    population = [index.bind(row) for row in fixture_block(db, plan["start_utc"], plan["stop_utc"])]
    by_fixture = defaultdict(list)
    unavailable = unique(plan["unavailable"], lambda r: positive(r["match_id"]))
    for row in unavailable.values():
        fields(row, "match_id", "reason")
        token(row["reason"])
    for view in sequence(plan["views"]):
        by_fixture[positive(view["match_id"])].append(view)
    require(not by_fixture.keys() & unavailable.keys(), "Source also listed as unavailable")
    covered = by_fixture.keys() | unavailable.keys()
    played = {r["match_id"] for r in population if r["stage"] == "complete" and r["forfeit"] == 0}
    require(played == covered, "Every played fixture must have all views or an unavailable reason")
    if not recheck:
        already_run = {mid for mid, in db.execute("""SELECT match_id FROM match_video_runs
            UNION SELECT match_id FROM studio_video_jobs""")}
        require(not played & already_run, "A held-out fixture has already been processed")
    selected = []
    counts = Counter(scheduled=len(population), completed=sum(r["stage"] == "complete" for r in population),
                     played=len(played), candidate_views=len(plan["views"]), failed_source=len(unavailable),
                     candidate_recordings=len(by_fixture))
    for row in population:
        mid = row["match_id"]
        if mid not in played:
            row["selection"] = "unplayed"
            continue
        require(start <= utc(row["kickoff_utc"]) < stop, "Kickoff outside the held-out UTC block")
        available = by_fixture.get(mid, [])
        unique(available, lambda v: token(v["source_key"]))
        overlap = [_view(view, catalogue, owners, dev, booked) for view in available]
        try:
            ctx = context(db, mid)
            counts["verified_11v11"] += 1
        except ValueError:
            row["selection"] = "invalid_lineup"
            continue
        if not available:
            row["selection"] = "unavailable"
            continue
        if not row["club_a"] or not row["club_b"] or row["club_a"] == row["club_b"]:
            row["selection"] = "ambiguous_clubs"
            continue
        clubs = _clubs(row)
        exposure = any(dev[k] & values for k, values in zip(("clubs", "slugs", "names"), clubs))
        if mid in dev["fixtures"] or exposure or any(overlap):
            row["selection"] = "development_overlap"
            continue
        # The ranking is independent of model output and provider ordering.
        pick = min(available, key=lambda v: digest([RULE_HASH, mid, v["source_key"]]))
        selected.append({**pick, **_roster(ctx, row)})
        row["selection"] = "eligible"
    counts.update("fixture_" + r["selection"] for r in population)
    require(selected, "No independent fixtures with verified sources")
    windows = draw(selected)
    counts["rate_windows"] = sum(w["sample"] == "rate" for w in windows)
    counts["stress_requested"] = sum(len(v["stress_ms"]) for v in selected)
    counts["stress_windows"] = len(windows) - counts["rate_windows"]
    mids = {w["match_id"] for w in windows}
    counts["drawn_fixtures"] = len(mids)
    frozen = dict(plan=plan, engine_sha=sha(engine_sha), inventory=dict(counts), population=population,
                  selected=[s for s in selected if s["match_id"] in mids], windows=windows,
                  dev_hashes=sorted(dev["hashes"]))
    return seal("registration", dict(created_utc=timestamp(), frozen=frozen))
