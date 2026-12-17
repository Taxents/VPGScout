"""Train & export 5-frame spatio-temporal RadarNet-v5 on real FC 27 11v11 timelines.

Targets the exact failure modes from the forensic audit:
  - Dark / low-contrast kits (navy, dark green, charcoal) on dark radar turf
  - Partial webcam / Twitch chat / sponsor overlays over the radar
  - 2D / 3D radar pitch corner regression + compression noise

Saves `radar_v5.pt`, `radar_v5.onnx`, `radar_v4.onnx`, and `radar_v5.meta.json`.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import time
import cv2
import numpy as np
import torch

from siege_engine.tracking.timeline import Timeline
from siege_engine.vision.models_v4 import RadarNetV4


RADAR_H, RADAR_W = 96, 144


def _sample_real_clips(timelines_dir: Path, max_clips: int, rng: np.random.Generator):
    """Collect real 5-frame (5, 23, 2) pitch-meter clips split strictly by match_id."""
    files = sorted(timelines_dir.glob("*/*.npz"))
    if not files:
        raise RuntimeError(f"No timeline .npz files found under {timelines_dir}")
    match_clips: dict[str, list[np.ndarray]] = {}
    per_file = max(30, max_clips // max(1, len(files)) + 8)
    for fp in files:
        try:
            tr = Timeline.load(fp)
            live = tr.live
            ok = np.flatnonzero(live & np.isfinite(tr.xy[:, 22, 0]))
            ok = ok[(ok >= 2) & (ok < len(live) - 2)]
            if len(ok) < 20:
                continue
            pick = rng.choice(ok, size=min(per_file, len(ok)), replace=False)
            clips = [tr.xy[int(t) - 2 : int(t) + 3].astype(np.float32) for t in pick]
            match_clips.setdefault(fp.parent.name, []).extend(clips)
        except Exception:
            continue
    mids = sorted(match_clips.keys())
    rng.shuffle(mids)
    split = max(1, int(0.82 * len(mids)))
    train_clips = [c for m in mids[:split] for c in match_clips[m]]
    val_clips = [c for m in mids[split:] for c in match_clips[m]] or train_clips[-300:]
    rng.shuffle(train_clips)
    rng.shuffle(val_clips)
    return train_clips[:max_clips], val_clips[: max(300, max_clips // 6)]


def _render_5frame_radar(clip_xy: np.ndarray, rng: np.random.Generator, *, hard_aug: bool = True):
    """Render 5 chronological radar frames -> (15, H, W), center heatmaps (4, H, W), corners (8,)."""
    turf_g = int(rng.integers(45, 95))
    turf_r = int(rng.integers(25, 55))
    turf_b = int(rng.integers(25, 55))
    line_col = (int(rng.integers(140, 210)),) * 3

    # Subtle radar box margin jitter so corner_head learns real pitch boundary regression
    mx = int(rng.integers(3, 10))
    my = int(rng.integers(3, 8))
    x0, y0, x1, y1 = mx, my, RADAR_W - 1 - mx, RADAR_H - 1 - my
    corners = np.array(
        [x0 / RADAR_W, y0 / RADAR_H, x1 / RADAR_W, y0 / RADAR_H,
         x1 / RADAR_W, y1 / RADAR_H, x0 / RADAR_W, y1 / RADAR_H],
        dtype=np.float32,
    )

    palette_bright = [(235, 45, 45), (45, 110, 245), (240, 235, 230), (240, 200, 35), (45, 215, 225)]
    palette_dark = [(35, 65, 40), (25, 35, 70), (35, 35, 42), (75, 25, 35), (50, 75, 55)]
    if hard_aug and rng.random() < 0.45:
        c0 = palette_dark[int(rng.integers(0, len(palette_dark)))]
        c1 = palette_bright[int(rng.integers(0, len(palette_bright)))]
    else:
        idx0, idx1 = rng.choice(len(palette_bright), size=2, replace=False)
        c0, c1 = palette_bright[idx0], palette_bright[idx1]
    if rng.random() < 0.5:
        c0, c1 = c1, c0
    gk_col = (245, 235, 40)

    # Identify deepest player per side on center frame as GK
    xy_mid = clip_xy[2]
    gk_slots = set()
    for side in (0, 1):
        sl = np.arange(side * 11, (side + 1) * 11)
        xs = xy_mid[sl, 0]
        ok = np.isfinite(xs)
        if ok.any():
            d_end = np.minimum(xs[ok], 105.0 - xs[ok])
            gk_slots.add(int(sl[ok][int(np.argmin(d_end))]))

    # Static webcam/overlay cutout stays fixed across all 5 frames (temporal cue!)
    occ = None
    ocol = None
    if hard_aug and rng.random() < 0.30:
        ow = int(rng.integers(18, 40))
        oh = int(rng.integers(14, 30))
        ox = int(rng.integers(0, RADAR_W - ow))
        oy = int(rng.integers(0, RADAR_H - oh))
        occ = (ox, oy, ox + ow, oy + oh)
        ocol = tuple(int(v) for v in rng.integers(15, 220, size=3))

    base = np.full((RADAR_H, RADAR_W, 3), (turf_r, turf_g, turf_b), dtype=np.uint8)
    cv2.rectangle(base, (x0, y0), (x1, y1), line_col, 1)
    cv2.line(base, ((x0 + x1) // 2, y0), ((x0 + x1) // 2, y1), line_col, 1)
    cv2.circle(base, ((x0 + x1) // 2, (y0 + y1) // 2), 11, line_col, 1)

    frames = []
    hm = np.zeros((4, RADAR_H, RADAR_W), dtype=np.float32)

    for fi in range(5):
        img = base.copy()
        xy = clip_xy[fi]
        for k in range(23):
            px, py = float(xy[k, 0]), float(xy[k, 1])
            if not (np.isfinite(px) and np.isfinite(py)):
                continue
            u = int(np.clip(round(x0 + (px / 105.0) * (x1 - x0)), x0, x1))
            v = int(np.clip(round(y0 + (py / 68.0) * (y1 - y0)), y0, y1))
            if occ and occ[0] <= u <= occ[2] and occ[1] <= v <= occ[3]:
                continue
            if k == 22:
                cv2.circle(img, (u, v), 2, (250, 250, 250), -1)
                ch = 2  # RadarNetV4 channel 2 = ball
            elif k in gk_slots:
                cv2.circle(img, (u, v), 3, gk_col, -1)
                cv2.circle(img, (u, v), 3, (15, 15, 15), 1)
                ch = 3  # RadarNetV4 channel 3 = gk_or_arrow
            else:
                col = c0 if k < 11 else c1
                cv2.circle(img, (u, v), 3, col, -1)
                cv2.circle(img, (u, v), 3, (15, 15, 15), 1)
                ch = 0 if k < 11 else 1
            if fi == 2:
                # Draw compact Gaussian peak (radius 4px) on target center heatmap
                u0, u1 = max(0, u - 4), min(RADAR_W, u + 5)
                v0, v1 = max(0, v - 4), min(RADAR_H, v + 5)
                gy, gx = np.mgrid[v0:v1, u0:u1]
                g = np.exp(-((gx - u) ** 2 + (gy - v) ** 2) / (2.0 * 1.5 ** 2))
                hm[ch, v0:v1, u0:u1] = np.maximum(hm[ch, v0:v1, u0:u1], g)

        if occ and ocol is not None:
            cv2.rectangle(img, (occ[0], occ[1]), (occ[2], occ[3]), ocol, -1)
        if hard_aug and rng.random() < 0.55:
            noise = rng.normal(0, rng.uniform(1.5, 6.0), size=img.shape)
            img = np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)
        frames.append(img.astype(np.float32).transpose(2, 0, 1) / 255.0)

    x = np.concatenate(frames, axis=0)  # (15, H, W)
    return x, hm, corners


def train_radar_v5(
    timelines_dir: Path,
    out_dir: Path,
    *,
    n_samples: int = 2400,
    epochs: int = 12,
    batch_size: int = 32,
    device: str = "cuda",
) -> dict:
    t0 = time.monotonic()
    rng = np.random.default_rng(2026)
    dev = torch.device(device if (device == "cpu" or torch.cuda.is_available()) else "cpu")

    train_clips, val_clips = _sample_real_clips(timelines_dir, n_samples, rng)
    X_tr = np.empty((len(train_clips), 15, RADAR_H, RADAR_W), dtype=np.float32)
    Y_tr = np.empty((len(train_clips), 4, RADAR_H, RADAR_W), dtype=np.float32)
    C_tr = np.empty((len(train_clips), 8), dtype=np.float32)
    for i, cl in enumerate(train_clips):
        X_tr[i], Y_tr[i], C_tr[i] = _render_5frame_radar(cl, rng, hard_aug=True)

    X_va = np.empty((len(val_clips), 15, RADAR_H, RADAR_W), dtype=np.float32)
    Y_va = np.empty((len(val_clips), 4, RADAR_H, RADAR_W), dtype=np.float32)
    C_va = np.empty((len(val_clips), 8), dtype=np.float32)
    for i, cl in enumerate(val_clips):
        X_va[i], Y_va[i], C_va[i] = _render_5frame_radar(cl, rng, hard_aug=True)

    x_tr_t = torch.from_numpy(X_tr).to(dev)
    y_tr_t = torch.from_numpy(Y_tr).to(dev)
    c_tr_t = torch.from_numpy(C_tr).to(dev)
    x_va_t = torch.from_numpy(X_va).to(dev)
    y_va_t = torch.from_numpy(Y_va).to(dev)
    c_va_t = torch.from_numpy(C_va).to(dev)

    model = RadarNetV4().to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=2.5e-3, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)

    best_val = 1e9
    best_state = None
    n_tr = len(x_tr_t)

    for _ in range(epochs):
        model.train()
        perm = torch.randperm(n_tr, device=dev)
        for i in range(0, n_tr, batch_size):
            idx = perm[i : i + batch_size]
            h_logits, c_pred = model(x_tr_t[idx])
            probs = torch.sigmoid(h_logits)
            w = 1.0 + 18.0 * y_tr_t[idx]
            hm_loss = (w * (probs - y_tr_t[idx]) ** 2).mean()
            c_loss = torch.nn.functional.smooth_l1_loss(c_pred, c_tr_t[idx])
            loss = hm_loss + 0.5 * c_loss
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
        sched.step()

        model.eval()
        with torch.no_grad():
            v_losses = []
            for i in range(0, len(x_va_t), batch_size):
                vh, vc = model(x_va_t[i : i + batch_size])
                vp = torch.sigmoid(vh)
                vw = 1.0 + 18.0 * y_va_t[i : i + batch_size]
                vl = (vw * (vp - y_va_t[i : i + batch_size]) ** 2).mean() + 0.5 * torch.nn.functional.smooth_l1_loss(vc, c_va_t[i : i + batch_size])
                v_losses.append(float(vl.item()))
            v_loss = float(np.mean(v_losses))
            if v_loss < best_val:
                best_val = v_loss
                best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if best_state is not None:
        model.load_state_dict(best_state)
    model.eval()

    # Held-out F1 + corner MAE evaluation
    tp = fp = fn = 0
    c_err_sum = 0.0
    with torch.no_grad():
        for i in range(0, len(x_va_t), batch_size):
            vh, vc = model(x_va_t[i : i + batch_size])
            vp = torch.sigmoid(vh).cpu().numpy()
            yt = Y_va[i : i + batch_size]
            gt = yt >= 0.50
            pr = vp >= 0.45
            tp += int((gt & pr).sum())
            fp += int((~gt & pr).sum())
            fn += int((gt & ~pr).sum())
            c_err_sum += float(torch.abs(vc - c_va_t[i : i + batch_size]).mean().item()) * len(yt)
    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    f1 = 2 * prec * rec / max(1e-9, prec + rec)
    corner_mae_px = (c_err_sum / max(1, len(Y_va))) * RADAR_W

    out_dir.mkdir(parents=True, exist_ok=True)
    pt_path = out_dir / "radar_v5.pt"
    onnx_v5 = out_dir / "radar_v5.onnx"
    onnx_v4 = out_dir / "radar_v4.onnx"
    torch.save({"state_dict": model.state_dict(), "val_loss": best_val, "f1": f1}, pt_path)

    model_cpu = model.to("cpu").eval()
    dummy = torch.zeros((1, 15, RADAR_H, RADAR_W), dtype=torch.float32)
    for target_onnx in (onnx_v5, onnx_v4):
        torch.onnx.export(
            model_cpu,
            dummy,
            str(target_onnx),
            input_names=["radar_5f_rgb"],
            output_names=["heatmaps", "corners"],
            dynamic_axes={"radar_5f_rgb": {0: "batch"}, "heatmaps": {0: "batch"}, "corners": {0: "batch"}},
            opset_version=17,
            dynamo=False,
        )

    elapsed = round(time.monotonic() - t0, 2)
    meta = {
        "model": "RadarNet-v5 (5-frame spatio-temporal)",
        "device": str(dev),
        "train_clips": len(train_clips),
        "val_clips": len(val_clips),
        "epochs": epochs,
        "val_loss": round(best_val, 5),
        "val_precision": round(prec, 4),
        "val_recall": round(rec, 4),
        "val_f1": round(f1, 4),
        "corner_mae_px": round(corner_mae_px, 2),
        "elapsed_sec": elapsed,
    }
    (out_dir / "radar_v5.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def main() -> None:
    ap = argparse.ArgumentParser(description="Train 5-frame RadarNet-v5 on real FC 27 formations")
    ap.add_argument("--timelines", default="siege-studio/dist/data/timelines")
    ap.add_argument("--out", default="siege-studio/models/v4")
    ap.add_argument("--samples", type=int, default=2400)
    ap.add_argument("--epochs", type=int, default=12)
    ap.add_argument("--device", default="cuda")
    args = ap.parse_args()
    meta = train_radar_v5(
        Path(args.timelines),
        Path(args.out),
        n_samples=args.samples,
        epochs=args.epochs,
        device=args.device,
    )
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
