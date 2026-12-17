"""Live bridge between trained EventSpotter-v4 and `scouting/events.py` with conservation guards.

Loads `siege-studio/models/v4/event_spotter_v4.pt` lazily (cached per process) and proposes
high-confidence spotted events (especially missed shots, saves, interceptions, and duels)
strictly inside clean valid intervals without duplicating existing rule-based events.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import numpy as np
import torch

from .spotter import EventSpotterV4, build_relational_features, decode_spotted_events


DEFAULT_CKPT = Path("siege-studio/models/v4/event_spotter_v4.pt")


@lru_cache(maxsize=1)
def load_spotter(ckpt_path: str = str(DEFAULT_CKPT)):
    p = Path(ckpt_path)
    if not p.is_file():
        return None
    obj = torch.load(p, weights_only=False, map_location="cpu")
    model = EventSpotterV4().eval()
    model.load_state_dict(obj["state_dict"])
    thresh = float(obj.get("metrics", {}).get("best_threshold", 0.72))
    return model, thresh


def propose_spotted_events(
    track,
    valid_mask: np.ndarray,
    *,
    power_fill: np.ndarray | None = None,
    audio_cues=None,
    ckpt_path: str = str(DEFAULT_CKPT),
) -> list:
    """Run trained EventSpotter-v4 on a Timeline in 10s chunks and return calibrated SpottedEvents."""
    loaded = load_spotter(ckpt_path)
    if loaded is None:
        return []
    model, thresh = loaded
    bf, pf, hf, nslots = build_relational_features(track, power_fill=power_fill, audio_cues=audio_cues)
    n = len(bf)
    if n < 12:
        return []

    win = 180  # 30-second inference chunks for fast CPU/GPU evaluation
    all_events = []
    with torch.inference_mode():
        for start in range(0, n, win):
            end = min(n, start + win)
            out = model(
                torch.from_numpy(bf[start:end])[None],
                torch.from_numpy(pf[start:end])[None],
                None,
                torch.from_numpy(hf[start:end])[None],
            )
            chunk = decode_spotted_events(
                out,
                nslots[start:end],
                valid_mask[start:end],
                min_action_conf=thresh,
                nms_ticks=5,
            )
            for ev in chunk:
                # Offset tick back to global match timeline
                all_events.append(type(ev)(
                    tick=ev.tick + start,
                    action=ev.action,
                    outcome=ev.outcome,
                    actor_slot=ev.actor_slot,
                    target_slot=ev.target_slot,
                    confidence=ev.confidence,
                    outcome_conf=ev.outcome_conf,
                ))
    return all_events
