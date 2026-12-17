"""Read-only, fail-closed CLI for preregistration, blind review and scoring."""
from __future__ import annotations

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from siege_engine.store import canonical, connect, digest

from .cohort import draft, inventory, register
from .metrics import evaluate, verdict
from .protocol import (CUTOFF, MIN_WINDOWS, RULES, WORKSHEET_RULES, VERSION, blank, read, require, save,
                       validate_review)
from .reviews import resolve
from .schema import schemas
from .snapshot import snapshot, steward, verify


def _engine():
    from siege_engine.release import engine_digest
    return engine_digest()


def _public(folder, packet):
    folder.mkdir(parents=True, exist_ok=False)
    template = blank(packet)
    save(folder / "packet.json", packet)
    save(folder / "response.json", template)
    html = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    bundle = canonical(dict(packet=packet, response=template)).replace("<", "\\u003c")
    require(html.count("/*BLIND_PAYLOAD*/null") == 1, "Missing blind worksheet template")
    with (folder / "review.html").open("x", encoding="utf-8") as out:
        out.write(html.replace("/*BLIND_PAYLOAD*/null", bundle))


def _separate(public, *private):
    public = public.resolve()
    require(not public.exists(), "Use a new empty review directory")
    for path in private:
        if path is not None:
            path = path.resolve()
            require(not (public.is_relative_to(path) or path.is_relative_to(public)),
                    "Private materials and public review must use separate directories")


def export(db, args):
    _separate(args.packet, args.private, args.registration, args.forecasts, args.db)
    require(not args.private.exists(), "Use a new private directory")
    forecasts = read(args.forecasts) if args.forecasts else None
    key, packet = snapshot(db, read(args.registration), forecasts, _engine())
    args.private.mkdir(parents=True, exist_ok=False)
    save(args.private / "key.json", key)
    save(args.private / "steward.json", steward(key["payload"]))
    _public(args.packet, packet)
    return dict(status="EXPORTED", packet_sha=digest(packet), key_sha=key["sha256"],
                windows=len(packet["windows"]), ratings=len(packet["ratings"]),
                forecasts_sealed=forecasts is not None, ratings_activated=False)


def import_reviews(db, args):
    key = read(args.key)
    data, packet = verify(db, key, _engine())
    replies = [read(args.first), read(args.second)]
    third = read(args.third) if args.third else None
    resolved = resolve(packet, *replies, third=third)
    if resolved["pending"]:
        pending = resolved["pending"]
        if args.adjudication:
            _separate(args.adjudication, args.key.parent, args.first, args.second, args.out, args.db)
            _public(args.adjudication, pending)
        result = verdict(["independent_adjudication"], disputed_windows=len(pending["windows"]),
                         disputed_ratings=len(pending["ratings"]), packet_sha=digest(pending),
                         agreement=resolved["agreement"])
    else:
        result = evaluate(data, resolved)
        result.update(packet_sha=digest(packet))
    result.update(registration_sha=data["registration"]["sha256"], key_sha=key["sha256"],
                  reviews_sha=[digest(doc) for doc in replies + ([third] if third is not None else [])])
    return result


def _cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)

    def command(name, help_text, *paths, optional=()):
        op = commands.add_parser(name, help=help_text)
        for flag in paths:
            op.add_argument("--" + flag, type=Path, required=flag not in optional)
        return op

    command("status", "Report current prerequisites without scoring the development set",
            "db", "out", optional=("out",))
    command("schema", "Describe the input formats and immutable scoring rules", "out", optional=("out",))
    plan = command("draft", "Prepare an unconfirmed private inventory for independent verification",
                   "db", "out")
    plan.add_argument("--start", default=CUTOFF.isoformat())
    plan.add_argument("--stop", required=True)
    command("register", "Freeze the complete block before running any held-out fixture", "db", "plan", "out")
    command("export", "Seal model outputs and prepare separate reviewer and steward files",
            "db", "registration", "forecasts", "private", "packet", optional=("forecasts",))
    command("check", "Validate one completed response without the private key", "packet", "response")
    command("import", "Score two independent responses or prepare a blinded dispute packet",
            "db", "key", "first", "second", "third", "adjudication", "out", optional=("third", "adjudication"))
    return parser


def _run(args):
    if args.action == "schema":
        return dict(version=VERSION, rules=RULES, schemas=schemas())
    if args.action == "check":
        packet = read(args.packet)
        require(packet["rules"] == WORKSHEET_RULES and packet["version"] == VERSION, "Wrong protocol")
        validate_review(packet, read(args.response))
        return dict(status="RESPONSE_COMPLETE", packet_sha=digest(packet))
    with closing(connect(args.db, read_only=True)) as db:
        db.execute("BEGIN")  # One consistent snapshot; no writer or schema migration.
        if args.action == "draft":
            from siege_engine.scouting.run import ALGORITHM
            return draft(db, args.start, args.stop, ALGORITHM)
        if args.action == "status":
            counts = inventory(db)
            missing = ["frozen_population_and_new_channels_and_clubs", "sealed_candidate_attempts",
                       "200_fully_observable_continuous_windows", "two_independent_full_motion_reviews",
                       "sealed_tactical_forecasts", "sealed_vpg_only_forecasts", "matched_heldout_ratings"]
            if not counts["verified_11v11"]:
                missing.append("played_post_2026_12_14_verified_11v11")
            return verdict(missing, inventory=counts, minimum_windows=MIN_WINDOWS,
                           earliest_fixture_utc=CUTOFF.isoformat(), stage="inventory_only")
        if args.action == "register":
            return register(db, read(args.plan), _engine())
        if args.action == "export":
            return export(db, args)
        return import_reviews(db, args)


def main(argv=None):
    args = _cli().parse_args(argv)
    try:
        result = _run(args)
        if getattr(args, "out", None):
            save(args.out, result)
        if args.action == "draft":
            print(canonical(dict(status="UNCONFIRMED_DRAFT", known_development=len(result["development"]),
                                 played_to_check=len(result["unavailable"]),
                                 linked_club_ids=len(result["club_ids"]),
                                 unresolved_channels=sum(not x["channel"] for x in result["development"]))))
        elif args.action == "register":
            print(canonical(dict(status="REGISTERED", registration_sha=result["sha256"],
                                 inventory=result["payload"]["frozen"]["inventory"])))
        elif args.action == "import":
            print(canonical({k: result[k] for k in ("status", "missing", "failed", "ratings_activated")}))
        else:
            print(canonical(result))
        return {"NOT_READY": 2, "THRESHOLDS_NOT_MET": 3}.get(result.get("status"), 0)
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, IndexError, OverflowError) as exc:
        print(canonical(verdict(["valid_" + args.action + "_inputs"], error=str(exc))))
        return 4


if __name__ == "__main__":
    raise SystemExit(main())
