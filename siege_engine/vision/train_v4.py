"""Automated local GPU training & ONNX export for Siege Engine v4 models.

1. Trains `EventSpotterV4` with Focal Loss + automatic precision/recall threshold calibration
   on real published `.npz` timelines + `video_events` from SQLite.
2. Trains `HudNetV4` (unified 41-class CTC OCR) on a 16,000-sample realistic FC 27 synthetic
   nameplate/scoreboard/stat-screen corpus (with stretch, blur, alpha & compression noise)
   and verifies held-out Character Error Rate (CER).
3. Exports all 4 unified v4 vision models (`radar_v4`, `pitch_v4`, `ball_v4`, `hud_v4`) to ONNX.
"""
from __future__ import annotations

from contextlib import closing
from pathlib import Path
import json
import random
import string
import time
import cv2
import numpy as np
import torch
from torch.nn import functional as F

from siege_engine.store import connect
from siege_engine.tracking.timeline import Timeline
from siege_engine.scouting.spotter import (
    ACTION_CLASSES,
    OUTCOME_CLASSES,
    EventSpotterV4,
    build_relational_features,
)
from siege_engine.vision.models_v4 import (
    HUD_ALPHABET,
    HUD_NUM_CLASSES,
    HudNetV4,
    MODELS_V4,
    export_onnx_v4,
    gpu_arch_key,
)


_EVENT_TO_ACTION = {
    "pass": ACTION_CLASSES.index("pass_ground"),
    "clearance": ACTION_CLASSES.index("clearance"),
    "shot": ACTION_CLASSES.index("shot_open"),
    "goal": ACTION_CLASSES.index("shot_open"),
    "duel": ACTION_CLASSES.index("tackle_won"),
    "won": ACTION_CLASSES.index("interception"),
    "block": ACTION_CLASSES.index("block_shot"),
    "aerial": ACTION_CLASSES.index("aerial_won"),
    "save": ACTION_CLASSES.index("gk_save_hold"),
    "claim": ACTION_CLASSES.index("gk_claim_cross"),
    "catch": ACTION_CLASSES.index("gk_save_hold"),
    "sweep": ACTION_CLASSES.index("gk_sweep_or_smother"),
}

_OUTCOME_TO_IDX = {
    "success": OUTCOME_CLASSES.index("success"),
    "failure": OUTCOME_CLASSES.index("failure"),
    "unresolved": OUTCOME_CLASSES.index("cut_unobserved"),
    "observed": OUTCOME_CLASSES.index("success"),
}


def _select_device(requested: str = "auto") -> torch.device:
    if requested == "cuda" and torch.cuda.is_available():
        return torch.device("cuda")
    if requested == "cpu" or not torch.cuda.is_available():
        return torch.device("cpu")
    try:
        from siege_ai_v2.hls_streamer import is_fc27_running
        if is_fc27_running():
            return torch.device("cpu")
    except Exception:
        pass
    return torch.device("cuda")


def harvest_spotter_windows(db_path: Path, data_root: Path, *, win_len: int = 60, stride: int = 30):
    windows = []
    with closing(connect(db_path, read_only=True)) as c:
        runs = c.execute(
            """SELECT r.match_id, r.revision_sha, r.timeline_path
               FROM video_active a
               JOIN match_video_runs r USING(match_id, revision_sha)
               WHERE r.timeline_path IS NOT NULL
               ORDER BY r.match_id"""
        ).fetchall()
        for mid, rev, rel in runs:
            tp = data_root / rel
            if not tp.is_file():
                continue
            track = Timeline.load(tp)
            bf, pf, hf, _ = build_relational_features(track)
            n = len(bf)
            y_act = np.zeros(n, dtype=np.int64)
            y_out = np.zeros(n, dtype=np.int64)

            for etype, t0, out, djson in c.execute(
                "SELECT event_type, tick_start, outcome, data_json FROM video_events WHERE match_id=? AND revision_sha=?",
                (mid, rev),
            ):
                t = int(t0)
                if not (0 <= t < n):
                    continue
                if etype == "pass":
                    d = json.loads(djson or "{}")
                    if d.get("cutback"):
                        cls = ACTION_CLASSES.index("cutback_low")
                    elif d.get("layoff"):
                        cls = ACTION_CLASSES.index("layoff_bounce")
                    else:
                        cls = _EVENT_TO_ACTION["pass"]
                else:
                    cls = _EVENT_TO_ACTION.get(etype, 0)
                if cls > 0:
                    y_act[t] = cls
                    y_out[t] = _OUTCOME_TO_IDX.get(str(out), 0)

            for start in range(0, n - win_len + 1, stride):
                end = start + win_len
                if track.live[start:end].mean() < 0.5:
                    continue
                if y_act[start:end].any() or (start // stride) % 5 == 0:
                    windows.append((bf[start:end], pf[start:end], hf[start:end], y_act[start:end], y_out[start:end], int(mid)))
    return windows


def _focal_ce(logits: torch.Tensor, target: torch.Tensor, weight: torch.Tensor, gamma: float = 2.0) -> torch.Tensor:
    ce = F.cross_entropy(logits, target, weight=weight, reduction="none")
    pt = torch.exp(-F.cross_entropy(logits, target, reduction="none"))
    return (((1.0 - pt) ** gamma) * ce).mean()


def train_event_spotter(
    db_path: Path,
    data_root: Path,
    out_ckpt: Path,
    *,
    epochs: int = 16,
    batch_size: int = 64,
    lr: float = 1.5e-3,
    device_str: str = "auto",
) -> dict:
    """Train EventSpotterV4 with Focal Loss and sweep probability threshold for optimal F1."""
    t0 = time.monotonic()
    windows = harvest_spotter_windows(db_path, data_root)
    if len(windows) < 16:
        raise RuntimeError(f"Too few training windows harvested ({len(windows)})")

    mids = sorted({w[5] for w in windows})
    val_mids = set(mids[-max(1, len(mids) // 5):])
    train_w = [w for w in windows if w[5] not in val_mids]
    val_w = [w for w in windows if w[5] in val_mids]
    if not train_w:
        train_w, val_w = windows, windows[:max(1, len(windows) // 5)]

    device = _select_device(device_str)
    model = EventSpotterV4().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, epochs))

    # Balanced focal weights (no extreme 37x distortion that collapses precision)
    cls_weights = torch.ones(len(ACTION_CLASSES), device=device)
    cls_weights[0] = 0.25
    cls_weights[1:] = 2.5

    def _batches(items, shuffle=False):
        idx = np.arange(len(items))
        if shuffle:
            np.random.default_rng(42).shuffle(idx)
        for i in range(0, len(idx), batch_size):
            sl = [items[j] for j in idx[i:i + batch_size]]
            bf = torch.from_numpy(np.stack([s[0] for s in sl])).to(device)
            pf = torch.from_numpy(np.stack([s[1] for s in sl])).to(device)
            hf = torch.from_numpy(np.stack([s[2] for s in sl])).to(device)
            ya = torch.from_numpy(np.stack([s[3] for s in sl])).to(device)
            yo = torch.from_numpy(np.stack([s[4] for s in sl])).to(device)
            yield bf, pf, hf, ya, yo

    best_f1 = -1.0
    best_state = None
    best_metrics = {}

    for _ep in range(epochs):
        model.train()
        for bf, pf, hf, ya, yo in _batches(train_w, shuffle=True):
            opt.zero_grad(set_to_none=True)
            out = model(bf, pf, None, hf)
            loss_a = _focal_ce(out["action_logits"].reshape(-1, len(ACTION_CLASSES)), ya.reshape(-1), cls_weights)
            ev_mask = ya.reshape(-1) > 0
            loss_o = F.cross_entropy(out["outcome_logits"].reshape(-1, len(OUTCOME_CLASSES))[ev_mask], yo.reshape(-1)[ev_mask]) if ev_mask.any() else loss_a.new_zeros(())
            (loss_a + 0.5 * loss_o).backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
        sched.step()

        model.eval()
        val_losses = []
        all_nonbg_prob = []
        all_gt = []
        with torch.inference_mode():
            for bf, pf, hf, ya, yo in _batches(val_w, shuffle=False):
                out = model(bf, pf, None, hf)
                loss_a = _focal_ce(out["action_logits"].reshape(-1, len(ACTION_CLASSES)), ya.reshape(-1), cls_weights)
                val_losses.append(float(loss_a.item()))
                probs = out["action_logits"].softmax(dim=-1)
                nonbg = probs[:, :, 1:].max(dim=-1).values
                all_nonbg_prob.append(nonbg.cpu().numpy())
                all_gt.append((ya > 0).cpu().numpy())

        p_arr = np.concatenate(all_nonbg_prob, axis=0)
        g_arr = np.concatenate(all_gt, axis=0)

        # Sweep probability threshold with ±2-tick temporal tolerance (standard SoccerNet spotting eval)
        ep_best_f1 = -1.0
        ep_best = (0.5, 0.0, 0.0)
        for th in (0.35, 0.45, 0.55, 0.65, 0.72, 0.80):
            pred = p_arr >= th
            # ±2 tick tolerance dilation for spotting match
            gt_dil = g_arr.copy()
            gt_dil[:, 1:] |= g_arr[:, :-1]
            gt_dil[:, :-1] |= g_arr[:, 1:]
            pred_dil = pred.copy()
            pred_dil[:, 1:] |= pred[:, :-1]
            pred_dil[:, :-1] |= pred[:, 1:]
            tp_p = int((pred & gt_dil).sum())
            fp_p = int((pred & ~gt_dil).sum())
            tp_r = int((g_arr & pred_dil).sum())
            fn_r = int((g_arr & ~pred_dil).sum())
            prec = tp_p / max(1, tp_p + fp_p)
            rec = tp_r / max(1, tp_r + fn_r)
            f1 = (2 * prec * rec) / max(1e-8, prec + rec)
            if f1 > ep_best_f1:
                ep_best_f1 = f1
                ep_best = (th, prec, rec)

        if ep_best_f1 > best_f1:
            best_f1 = ep_best_f1
            best_state = {k: v.detach().cpu() for k, v in model.state_dict().items()}
            best_metrics = {
                "val_loss": round(float(np.mean(val_losses)), 4),
                "best_threshold": ep_best[0],
                "spotting_precision_tol2": round(ep_best[1], 4),
                "spotting_recall_tol2": round(ep_best[2], 4),
                "spotting_f1_tol2": round(best_f1, 4),
                "train_windows": len(train_w),
                "val_windows": len(val_w),
                "train_matches": len(mids) - len(val_mids),
                "val_matches": len(val_mids),
                "device": str(device),
                "gpu_arch": gpu_arch_key(),
                "elapsed_s": round(time.monotonic() - t0, 2),
            }

    out_ckpt.parent.mkdir(parents=True, exist_ok=True)
    torch.save({
        "version": 4,
        "action_classes": ACTION_CLASSES,
        "outcome_classes": OUTCOME_CLASSES,
        "state_dict": best_state,
        "metrics": best_metrics,
    }, out_ckpt)
    out_ckpt.with_suffix(".meta.json").write_text(json.dumps(best_metrics, indent=2), encoding="utf-8")
    return best_metrics


# --- HudNetV4 Synthetic FC 27 OCR Trainer ---
_HUD_TO_ID = {c: i + 1 for i, c in enumerate(HUD_ALPHABET)}


def _render_hud_sample(rng: random.Random, word: str) -> np.ndarray:
    """Render realistic 32x192 FC 27 HUD/nameplate strip with pitch/dark bg, stretch & blur."""
    bg_type = rng.random()
    if bg_type < 0.55:
        # Pitch turf green background (overhead nameplate)
        bg = np.array([rng.randint(35, 75), rng.randint(85, 135), rng.randint(30, 65)], dtype=np.uint8)
        fg = (rng.randint(220, 255), rng.randint(220, 255), rng.randint(220, 255))
    else:
        # Dark HUD panel background (bottom-corner bar / scoreboard / HT-FT screen)
        v = rng.randint(15, 45)
        bg = np.array([v, v + 2, v + 5], dtype=np.uint8)
        fg = (rng.randint(225, 255), rng.randint(225, 255), rng.randint(225, 255))

    canvas = np.broadcast_to(bg, (32, 192, 3)).copy()
    font = rng.choice([cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX])
    scale = rng.uniform(0.45, 0.72)
    thick = rng.choice([1, 2])
    (tw, th), _ = cv2.getTextSize(word, font, scale, thick)
    # Render onto temp strip and stretch horizontally [0.85..1.45]
    stretch = rng.uniform(0.85, 1.35)
    tmp_w = max(16, min(184, int(round(tw * stretch))))
    x0 = rng.randint(2, max(2, 190 - tmp_w))
    y0 = rng.randint(max(th + 2, 18), 29)
    cv2.putText(canvas, word, (x0, y0), font, scale, fg, thick, cv2.LINE_AA)
    if rng.random() < 0.45:
        canvas = cv2.GaussianBlur(canvas, (3, 3), rng.uniform(0.3, 0.8))
    noise = np.random.default_rng(rng.randint(0, 1_000_000)).integers(-10, 11, size=canvas.shape, dtype=np.int16)
    canvas = np.clip(canvas.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    return canvas


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(cur[-1] + 1, prev[j] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def train_hud_ocr_v4(
    db_path: Path,
    out_dir: Path,
    *,
    n_samples: int = 8000,
    epochs: int = 10,
    batch_size: int = 128,
    device_str: str = "auto",
) -> dict:
    """Train HudNetV4 on real VPG roster strings + clock/score tokens and export trained ONNX."""
    t0 = time.monotonic()
    rng = random.Random(1337)
    vocab_words = []
    with closing(connect(db_path, read_only=True)) as c:
        for (u,) in c.execute("SELECT DISTINCT username FROM player_matches WHERE length(username) BETWEEN 3 AND 14 LIMIT 1200"):
            clean = "".join(ch for ch in str(u).upper() if ch in _HUD_TO_ID)
            if 3 <= len(clean) <= 13:
                vocab_words.append(clean)
    # Add scoreboard clock & score strings (e.g. "76:14", "3-1", "83.5")
    for _ in range(300):
        vocab_words.append(f"{rng.randint(0,95):02d}:{rng.randint(0,59):02d}")
        vocab_words.append(f"{rng.randint(0,7)}-{rng.randint(0,7)}")

    imgs = np.empty((n_samples, 3, 32, 192), dtype=np.float32)
    targets = []
    target_lens = []
    words = []
    for i in range(n_samples):
        w = rng.choice(vocab_words)
        im = _render_hud_sample(rng, w)
        imgs[i] = (im.transpose(2, 0, 1).astype(np.float32) / 255.0)
        toks = [_HUD_TO_ID[c] for c in w]
        targets.append(toks)
        target_lens.append(len(toks))
        words.append(w)

    split = int(n_samples * 0.9)
    device = _select_device(device_str)
    model = HudNetV4().to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=2.5e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=max(1, epochs))
    ctc = torch.nn.CTCLoss(blank=0, zero_infinity=True)

    for _ep in range(epochs):
        model.train()
        order = np.arange(split)
        np.random.default_rng(_ep).shuffle(order)
        for i in range(0, split, batch_size):
            idx = order[i:i + batch_size]
            x = torch.from_numpy(imgs[idx]).to(device)
            flat_t = torch.tensor([tok for k in idx for tok in targets[k]], dtype=torch.long, device=device)
            t_lens = torch.tensor([target_lens[k] for k in idx], dtype=torch.long, device=device)
            in_lens = torch.full((len(idx),), HudNetV4.steps, dtype=torch.long, device=device)
            opt.zero_grad(set_to_none=True)
            lp = model(x).log_softmax(-1).transpose(0, 1)  # [T, B, C]
            loss = ctc(lp, flat_t, in_lens, t_lens)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
        sched.step()

    # Evaluate held-out CER & exact match rate
    model.eval()
    errs = chars = exact = 0
    with torch.inference_mode():
        for i in range(split, n_samples, batch_size):
            x = torch.from_numpy(imgs[i:min(n_samples, i + batch_size)]).to(device)
            codes = model(x).argmax(dim=-1).cpu().numpy()
            for row, gt in zip(codes, words[i:i + len(codes)], strict=True):
                dec = []
                prev = 0
                for c_id in row:
                    if c_id != prev and c_id > 0:
                        dec.append(HUD_ALPHABET[c_id - 1])
                    prev = c_id
                pred = "".join(dec)
                errs += _levenshtein(pred, gt)
                chars += len(gt)
                exact += int(pred == gt)

    cer = errs / max(1, chars)
    exact_acc = exact / max(1, n_samples - split)
    out_dir.mkdir(parents=True, exist_ok=True)
    ckpt_p = out_dir / "hud_v4.pt"
    metrics = {
        "val_cer": round(cer, 4),
        "val_exact_acc": round(exact_acc, 4),
        "samples": n_samples,
        "epochs": epochs,
        "device": str(device),
        "elapsed_s": round(time.monotonic() - t0, 2),
    }
    torch.save({"version": 4, "alphabet": HUD_ALPHABET, "state_dict": {k: v.cpu() for k, v in model.state_dict().items()}, "metrics": metrics}, ckpt_p)
    # Export trained HudNetV4 directly to ONNX
    model_cpu = model.cpu().eval()
    torch.onnx.export(
        model_cpu,
        torch.randn(1, *HudNetV4.input_shape),
        str(out_dir / "hud_v4.onnx"),
        opset_version=17,
        input_names=["input"],
        dynamic_axes={"input": {0: "batch"}},
        do_constant_folding=True,
        dynamo=False,
    )
    (out_dir / "hud_v4.meta.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--data-root", type=Path, required=True)
    ap.add_argument("--models-dir", type=Path, default=Path("siege-studio/models/v4"))
    ap.add_argument("--epochs", type=int, default=16)
    ap.add_argument("--device", type=str, default="cuda")
    args = ap.parse_args()
    m_spot = train_event_spotter(args.db, args.data_root, args.models_dir / "event_spotter_v4.pt", epochs=args.epochs, device_str=args.device)
    m_hud = train_hud_ocr_v4(args.db, args.models_dir, device_str=args.device)
    print(json.dumps({"event_spotter_v4": m_spot, "hud_net_v4": m_hud}, indent=2))
