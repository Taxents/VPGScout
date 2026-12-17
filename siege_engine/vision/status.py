"""Optional same-frame shirt panels. Nothing here assigns a body to a name.

Only read panels at measured overhead candidates. A panel must independently
decode to a complete, unambiguous registered handle and a legal shirt number.
Never use the overhead prediction to choose between possible digit splits.
"""
from __future__ import annotations

from collections import defaultdict
import re

import cv2
import torch


def _key(text):
    return re.sub("[^A-Z0-9]", "", text.upper())


def _dictionary(table, verified):
    alternatives = defaultdict(set)
    trusted = set()
    for tag, uid in table.items():
        name = _key(tag)
        alternatives[name].add(int(uid))
        if (tag in verified and len(name) >= 5 and not name.isdigit()
                and sum(c.isalpha() for c in name) >= 2):
            trusted.add(name)
    return dict(alternatives), trusted


def _resolve(text, side, dictionary):
    """Treat all legal shirt boundaries as competitors, including display names."""
    alternatives, trusted = dictionary
    value = _key(text)
    candidates = []
    for width in (1, 2):
        label, number = ((value[width:], value[:width]) if side == 0
                         else (value[:-width], value[-width:]))
        if (not label or label not in alternatives or not number.isdigit()
                or number.startswith("0")):
            continue
        candidates.extend((label, int(number), uid) for uid in alternatives[label])
    if len(candidates) != 1 or candidates[0][0] not in trusted:
        return None
    _, number, uid = candidates[0]
    return int(uid), int(number)


def capture(rgb, ticks, samples):
    """Transfer only candidate-timed 720p panel strips, never entire frames."""
    if tuple(rgb.shape[1:]) != (720, 1280, 3) or not samples:
        return {}
    wanted = {loc[0] for loc, _ in samples}
    slots = [i for i, t in enumerate(ticks) if int(t) in wanted]
    if not slots:
        return {}
    indices = torch.as_tensor(slots, device=rgb.device)
    strips = torch.stack((rgb[indices, 647:674, 64:241], rgb[indices, 647:674, 1040:1217]), 1)
    pairs = strips.flip(-1).cpu().numpy()
    return {int(ticks[i]): (pair[0, :, :175], pair[1]) for i, pair in zip(slots, pairs, strict=True)}


def read(engine, panels, overhead, dictionary, *, count=None):
    """Launch expensive OCR only after a stronger full overhead read at this tick."""
    alternatives, trusted = dictionary
    eligible = {u for k in trusted if len(alternatives[k]) == 1 for u in alternatives[k]}
    ticks = {hit["tick"] for hit in overhead
             if hit["uid"] in eligible and hit["votes"] >= 2 and not hit.get("conflict")}
    samples = [(t, side, image) for t in sorted(ticks & panels.keys())
               for side, image in enumerate(panels[t])]
    if not samples:
        return []
    if count is not None:
        count(len(samples))
    crops = [cv2.resize(im, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
             for _, _, im in samples]
    text, _ = engine.text_recognizer(crops)
    result = []
    for (tick, side, _), (word, q) in zip(samples, text, strict=True):
        if not .80 <= float(q) <= 1.:
            continue
        answer = _resolve(word, side, dictionary)
        if answer:
            uid, number = answer
            result.append(dict(tick=int(tick), side=side, uid=uid, number=number, q=round(float(q), 4)))
    return result


def unique(rows):
    """One numerical observation per panel, even across a recognition batch edge."""
    by_panel = defaultdict(dict)
    for row in rows:
        k = row["uid"], row["number"]
        group = by_panel[row["tick"], row["side"]]
        if k not in group or row["q"] > group[k]["q"]:
            group[k] = row
    return [next(iter(g.values())) for _, g in sorted(by_panel.items()) if len(g) == 1]
