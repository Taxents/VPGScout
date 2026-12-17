"""Evaluate the OCR model, roster ranking and conservative acceptance separately.

The learned top-one proposal is not itself proof of a player's identity. An
assistant transcription or teacher disagreement cannot certify human accuracy.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from contextlib import closing
import json
from pathlib import Path
import statistics
import time

import numpy as np
import torch

from siege_engine.store import connect, context
from .name_reader import aliases, coalesce
from .ocr_candidate import Candidate, confirmed, observations, _single
from .ocr_corpus import HELD, STYLE, sha
from .ocr_ctc import RosterScores
from .ocr_data import sources, audit, account, measured, teacher
from .ocr_gpu import ALPHABET, ResidualReader, greedy, identify, read_model
from .ocr_train import distance


def references(path, held):
    result = json.loads(Path(path).read_bytes())
    if (result.get("schema") != 1 or result.get("reference") not in ("assistant_visual", "human_review")
            or set(map(str, result["fixtures"])) != set(held)):
        raise ValueError("Invalid transcription reference")
    labels = result["labels"]
    if any(v is not None and (not isinstance(v, str) or not v or set(v) - set(ALPHABET))
           for v in labels.values()):
        raise ValueError("Invalid ASCII reference")
    return result


def _device(backend):
    if backend != "cpu":
        from siege_ai_v2.gpu_bench import guard
        guard()
        return "cuda", guard
    return "cpu", lambda: None


def _tensor(images, device, half):
    x = torch.from_numpy(images).to(device)
    if x.ndim == 3:
        x = x[:, None]
    else:
        x = x.permute(0, 3, 1, 2)
    x = (235. - x.float()) / 120.
    return x.half().contiguous() if half else x.contiguous()


def outcomes(items, table, words, proposals, ranked, labels):
    totals = Counter()
    for (name, confidence, key), (word, _), proposal, row in zip(items, words, proposals, ranked, strict=True):
        expected = account(name, confidence, table)
        prediction = row[0]
        if expected is not None:
            totals["teacher_roster"] += 1
            totals["top1_agreement"] += int(prediction == expected)
            totals["top3_agreement"] += int(expected in row)
            totals["accepted_agreement"] += int(bool(proposal and proposal[0] == expected))
            totals["accepted_conflicts"] += int(bool(proposal and proposal[0] != expected))
        totals["crops"] += 1
        totals["accepted"] += int(proposal is not None)
        truth = labels.get(key)
        if not truth:
            continue
        base = teacher(name, confidence)
        top = str(name[int(np.argmax(confidence))])
        totals["visual"] += 1
        totals["characters"] += len(truth)
        totals["teacher_edits"] += distance(truth, base)
        totals["max_conf_edits"] += distance(truth, top)
        totals["student_edits"] += distance(truth, word)
        totals["teacher_exact"] += int(truth == base)
        totals["student_exact"] += int(truth == word)
        uid = table.get(truth)
        if uid is not None:
            totals["visual_roster"] += 1
            totals["visual_student_hits"] += int(prediction == uid)
            totals["visual_teacher_hits"] += int(expected == uid)
            totals["visual_strict_hits"] += int(bool(proposal and proposal[0] == uid))
            totals["visual_strict_errors"] += int(bool(proposal and proposal[0] != uid))
        elif proposal:
            totals["visual_outside_proposals"] += 1
    return totals


def rates(counts):
    def ratio(a, b):
        return counts[a] / counts[b] if counts[b] else None
    return dict(counts=dict(counts), student_cer=ratio("student_edits", "characters"),
                teacher_cer=ratio("teacher_edits", "characters"),
                max_conf_cer=ratio("max_conf_edits", "characters"),
                roster_top1_recall=ratio("top1_agreement", "teacher_roster"),
                conservative_recall=ratio("accepted_agreement", "teacher_roster"),
                visual_student_recall=ratio("visual_student_hits", "visual_roster"),
                visual_teacher_recall=ratio("visual_teacher_hits", "visual_roster"))


def _positions(data):
    styles = {v:k for k,v in STYLE.items()}
    return [(int(t),float(x),float(y),styles[int(style)],int(mark))
            for t,(x,y),style,mark in zip(data["tick"],data["xy"],data["style"],data["marker"],strict=True)]


def _capture_quality(shard, data, positions, scorer, verified, results, *, decisions=False):
    """Teacher agreement on each sensor. Paired probes never increase base recall."""
    groups = defaultdict(Counter)
    for i, (word, proposal, ranked) in enumerate(results):
        admitted = proposal
        if not decisions and not any(observations([positions[i]],scorer.table,verified,[word],[proposal])):
            admitted = None
        values = outcomes([(shard.names[i],shard.confidence[i],shard.ids[i])],
                          scorer.table,[word],[admitted],[ranked],{})
        kind = "paired" if data["paired"][i] else "base"
        groups[kind].update(values)
        groups[kind+"_"+positions[i][3]].update(values)
    if groups["base"]["crops"] + groups["paired"]["crops"] != len(shard.images):
        raise ValueError("Incomplete measured recognition pass")
    return {k:rates(v) for k,v in sorted(groups.items())}


def _admitted(positions, table, verified, words, proposals):
    """Keep the original CTC ranking, but report only deployable word decisions."""
    return [proposal if _single(pos,table,verified,word,proposal) else None
            for pos,word,proposal in zip(positions,words,proposals,strict=True)]


@torch.inference_mode()
def _batch(net, scorer, x, *, positions=None, verified=(), check=False, secondary=None):
    logits = net(x)
    if secondary is None:
        words, answers, ranks, _ = scorer.recognize(logits)
        rows = (list(observations(positions,scorer.table,verified,words,answers))
                if positions is not None else [])
        decisions = None
    else:
        other = secondary(x)
        main = len(x)
        raw = scorer.recognize(torch.cat((logits,other),0))
        words, answers, ranks = [r[:main] for r in raw[:3]]
        if check and (raw[0][main:] != greedy(other) or raw[1][main:] != identify(other,scorer.table)):
            raise ValueError("Second OCR reader disagrees with the CTC reference")
        decisions = list(confirmed(positions,scorer.table,verified,raw))
        rows = [r for r in decisions if r]
    if check and (words != greedy(logits) or answers != identify(logits,scorer.table)):
        raise ValueError("Fused OCR decisions disagree with the reference implementation")
    if decisions is not None:
        answers = [(r["uid"],r["q"]) if r else None for r in decisions]
    return words, answers, ranks, rows


@torch.inference_mode()
def timed(net, scorer, images, *, device, repeats, pulse, positions=None, verified=(), secondary=None):
    """Include strip upload, normalization, model, CTC, readout and decisions."""
    def sync():
        if device == "cuda":
            torch.cuda.synchronize()
    def once(*, retain=False):
        rows, results = [], []
        for i in range(0, len(images), 64):
            x = _tensor(images[i:i+64], device, device == "cuda")
            samples = positions[i:i+64] if positions is not None else None
            words, answers, ranks, accepted = _batch(net,scorer,x,positions=samples,
                                                     verified=verified,secondary=secondary)
            rows.extend(accepted)
            if retain:
                results.extend(zip(words,answers,ranks,strict=True))
        if positions is not None:
            coalesce(rows)
        return results
    if not len(images):
        return None
    if repeats < 1:
        raise ValueError("At least one timing trial is required")
    pulse()
    predictions = once(retain=True)
    times = []
    for _ in range(repeats):
        pulse()
        sync()
        start = time.perf_counter()
        once()
        sync()
        times.append(time.perf_counter() - start)
    timing = dict(crops=len(images), batch=64, trials_s=times, median_s=statistics.median(times),
                  maximum_s=max(times))
    return (timing, predictions) if positions is not None else timing


@torch.inference_mode()
def evaluate(public, database, weights, reference, *, backend="cpu", captures=(), plan=None,
             time_captures=(), repeats=3, confirm=None):
    if confirm is not None and (backend!="trt" or plan is None or len(confirm)!=2):
        raise ValueError("Confirmation needs two verified TensorRT OCR plans")
    device, pulse = _device(backend)
    torch.set_num_threads(1)
    shards = sources(public, captures)
    inventory = audit(shards)
    refs = references(reference, HELD)
    targets = refs["labels"]
    active = {s for shard in shards if shard.mid in HELD for s in shard.ids}
    if set(targets) != active:
        raise ValueError("Reference must cover every held-out image, using null for unreadable text")
    model = read_model(weights, "cpu")
    residual = isinstance(model, ResidualReader)
    training_verified = False
    secondary = None
    confirmation = None
    trained = set()
    if residual:
        for weight in [weights]+([confirm[0]] if confirm else []):
            training = json.loads(Path(weight).with_suffix(".json").read_bytes())
            if (training.get("model_sha") != sha(weight) or training.get("version") != 2
                    or training["training"]["held"] != inventory["held"]
                    or not all(row in inventory["files"] for row in training["training"]["files"])):
                raise ValueError("Incompatible training receipt or holdout")
            trained.update(row["fixture"] for row in training["training"]["files"] if not row["held"])
        training_verified = True
    if backend == "trt":
        from .ocr_export import load_plan
        if plan is None or not residual:
            raise ValueError("Supply the candidate's verified TensorRT OCR directory")
        if confirm is not None:
            Candidate({},(),(weights,plan,*confirm))
            secondary = load_plan(confirm[1],confirm[0])
            confirmation = dict(weights_sha=sha(confirm[0]),plan_sha=sha(Path(confirm[1])/"192x32.engine"))
        net = load_plan(plan, weights)
    else:
        net = model.to(device)
        if device == "cuda":
            net = net.half()
    per_fixture = {}
    totals = Counter()
    seen = set()
    latency = []
    timing_sources = [Path(p).resolve() for p in time_captures]
    distinct_clocks, distinct_sources = set(), set()
    in_training = trained if training_verified else None
    with closing(connect(database, read_only=True)) as db:
        def vocabulary(shard):
            ctx = context(db, int(shard.mid))
            if shard.meta.get("roster_sha", ctx["sha"]) != ctx["sha"]:
                raise ValueError("Fixture roster has changed")
            table, verified = aliases(db, ctx)
            return table, verified, RosterScores(table, device)
        for shard in shards:
            if shard.mid not in HELD:
                continue
            table, verified, scorer = vocabulary(shard)
            counts = Counter()
            choice = []
            for i, key in enumerate(shard.ids):
                if key not in seen:
                    choice.append(i)
                    seen.add(key)
            image = shard.rgb if residual else shard.gray
            styles = {v:k for k,v in STYLE.items()}
            for i in range(0, len(choice), 64):
                pulse()
                indices = choice[i:i+64]
                batch = np.stack([image(j) for j in indices])
                # The original 24x128 reference set consists of badge crops.
                positions = [(j,0,0,styles[shard.styles[j]] if shard.styles is not None else "badge",0)
                             for j in indices]
                words,proposals,ranks,_ = _batch(net,scorer,_tensor(batch,device,device=="cuda"),
                    positions=positions,verified=verified,check=True,secondary=secondary)
                if secondary is None:
                    # The roster recurrence has a .90 floor. Display and shirt
                    # words must separately pass the .94 admission used in video.
                    proposals = _admitted(positions,table,verified,words,proposals)
                rec = [(shard.names[j], shard.confidence[j], shard.ids[j]) for j in indices]
                counts.update(outcomes(rec, table, words, proposals, ranks, targets))
            totals.update(counts)
            per_fixture[shard.receipt] = dict(mid=int(shard.mid), aliases=len(table), **rates(counts))
        if timing_sources:
            for folder in sorted(timing_sources):
                shard, data, proof = measured(folder)
                clock = (shard.meta["vod"], shard.meta["start_us"])
                if clock in distinct_clocks or proof["source_sha"] in distinct_sources:
                    raise ValueError("Repeated benchmark source or camera interval")
                distinct_clocks.add(clock)
                distinct_sources.add(proof["source_sha"])
                _, verified, scorer = vocabulary(shard)
                positions = _positions(data)
                replay, results = timed(net, scorer, shard.images if residual else np.stack(
                    [shard.gray(i) for i in range(len(shard.images))]),
                    device=device,repeats=repeats,pulse=pulse,positions=positions,verified=verified,
                    secondary=secondary)
                replay.update(mid=int(shard.mid), receipt=shard.receipt, ticks=shard.meta["ticks"],
                              live=shard.meta["live"], **proof,
                              training_fixture=(int(shard.mid) in in_training if in_training is not None else None),
                              teacher_comparison=_capture_quality(shard,data,positions,scorer,verified,
                                                                  results,decisions=secondary is not None))
                latency.append(replay)
    report = rates(totals)
    human = refs["reference"] == "human_review" and refs.get("independent_human") is True
    gates = dict(independent_human=human, training_receipt=training_verified, corpus_size=inventory["unique_train"] +
                 inventory["unique_held"] >= 19115, source_integrity=inventory["source_join_complete"],
                 cer=bool(report["student_cer"] is not None and report["student_cer"] <= min(
                     report["teacher_cer"], report["max_conf_cer"])),
                 roster=bool(report["roster_top1_recall"] is not None and report["roster_top1_recall"] >= .98),
                 trt_fp16=backend == "trt", residual=residual,
                 measured_crops_under_budget=bool(latency and all(
                     r["median_s"] <= .8 and r["ticks"] >= 6120 and r["clock_qualified"] for r in latency)))
    return dict(schema=1, backend=backend, weights_sha=sha(weights), reference_sha=sha(reference),
                confirmation=confirmation,primary_plan_sha=sha(Path(plan)/"192x32.engine") if backend=="trt" else None,
                reference=refs["reference"], inventory=inventory, metrics=report, fixtures=per_fixture,
                recognition_timing=latency, gates=gates, approved=False,
                note="Recognition-only timing starts at normalized-size input strips. Full extraction is a separate gate.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("public", "database", "weights", "reference", "out"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--backend", choices=("cpu", "cuda", "trt"), default="cpu")
    cli.add_argument("--plan", type=Path)
    cli.add_argument("--confirm", nargs=2, type=Path, metavar=("WEIGHTS","PLAN"))
    cli.add_argument("--capture", dest="captures", action="append", type=Path, default=[])
    cli.add_argument("--time-capture", dest="time_captures", action="append", type=Path, default=[])
    cli.add_argument("--repeats", type=int, default=3)
    args = vars(cli.parse_args())
    out = args.pop("out")
    if out.exists():
        raise FileExistsError(out)
    result = evaluate(**args)
    with out.open("x", encoding="utf-8") as file:
        json.dump(result, file, indent=2, allow_nan=False)
    summary = {k:result[k] for k in ("metrics","gates","confirmation")}
    summary["recognition_timing"] = [{k:row[k] for k in ("mid","crops","median_s","maximum_s")}
                                     for row in result["recognition_timing"]]
    print(json.dumps(summary, indent=2))
