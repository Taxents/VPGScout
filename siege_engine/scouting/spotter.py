"""Learned Spatio-Temporal Event & Possession Spotter (EventSpotter-v4).

Replaces compounding geometric veto cascades with a calibrated Multi-Scale Dilated TCN +
Bidirectional Transformer fusing:
  - 6 Hz ball kinematics + 8-nearest-player relational graph (from Timeline .npz)
  - Optional 128-d ball-centered visual crop embeddings (160x160 VRAM crops)
  - Optional 16-d HUD power-bar / scoreboard / audio cue context (trained with modality dropout)

Outputs four temperature-calibrated heads:
  1. Possession state (26 classes: slot 0..21, loose, contested, flight, dead)
  2. Dense action class (23 classes: none + 22 mutually exclusive FC 27 action types)
  3. Symmetric outcome class (8 classes: success, failure, out_of_play, goal, saved, blocked, off_target, cut_unobserved)
  4. Actor & Target pointer logits over the 8 ball-nearest player slots
"""
from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F


ACTION_CLASSES = (
    "none",
    "pass_ground", "pass_driven", "pass_through", "pass_lob_switch",
    "cross_high", "cutback_low", "layoff_bounce", "clearance", "carry_progressive",
    "shot_open", "shot_header", "shot_set_piece",
    "tackle_won", "tackle_lost", "interception", "block_shot",
    "aerial_won", "aerial_lost",
    "gk_save_hold", "gk_save_parry", "gk_claim_cross", "gk_sweep_or_smother",
)

OUTCOME_CLASSES = (
    "success", "failure", "out_of_play", "goal", "saved", "blocked", "off_target", "cut_unobserved",
)


class _DilatedRes1d(nn.Module):
    def __init__(self, ch: int, dilation: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv1d(ch, ch, 3, padding=dilation, dilation=dilation, bias=False),
            nn.BatchNorm1d(ch),
            nn.SiLU(inplace=True),
            nn.Conv1d(ch, ch, 3, padding=dilation, dilation=dilation, bias=False),
            nn.BatchNorm1d(ch),
        )

    def forward(self, x):
        return F.silu(x + self.net(x), inplace=True)


class EventSpotterV4(nn.Module):
    """Compact ~3.2M-parameter multimodal temporal event & possession spotter."""

    def __init__(
        self,
        *,
        ball_dim: int = 10,
        player_dim: int = 12,
        visual_dim: int = 128,
        hud_dim: int = 16,
        d_model: int = 192,
        n_heads: int = 4,
        n_layers: int = 2,
    ):
        super().__init__()
        self.player_enc = nn.Sequential(
            nn.Linear(player_dim, 64),
            nn.SiLU(inplace=True),
            nn.Linear(64, 64),
        )
        self.player_attn = nn.MultiheadAttention(64, num_heads=4, batch_first=True)
        self.visual_proj = nn.Sequential(nn.Linear(visual_dim, 64), nn.SiLU(inplace=True))
        self.in_proj = nn.Sequential(
            nn.Linear(ball_dim + 64 + 64 + hud_dim, d_model),
            nn.LayerNorm(d_model),
            nn.SiLU(inplace=True),
        )
        self.tcn = nn.Sequential(
            _DilatedRes1d(d_model, 1),
            _DilatedRes1d(d_model, 2),
            _DilatedRes1d(d_model, 4),
        )
        enc_layer = nn.TransformerEncoderLayer(
            d_model=d_model,
            nhead=n_heads,
            dim_feedforward=d_model * 2,
            dropout=0.1,
            activation="gelu",
            batch_first=True,
            norm_first=True,
        )
        self.transformer = nn.TransformerEncoder(enc_layer, num_layers=n_layers, enable_nested_tensor=False)
        self.poss_head = nn.Linear(d_model, 26)
        self.action_head = nn.Linear(d_model, len(ACTION_CLASSES))
        self.outcome_head = nn.Linear(d_model, len(OUTCOME_CLASSES))
        self.pointer_proj = nn.Linear(d_model, 128)  # 64 actor query + 64 target query
        self.temperature = nn.Parameter(torch.ones(3))  # poss, action, outcome calibration

    def forward(
        self,
        ball_feat: torch.Tensor,      # [B, T, 10]
        player_feat: torch.Tensor,    # [B, T, 8, 12]
        visual_feat: torch.Tensor | None = None,  # [B, T, 128]
        hud_feat: torch.Tensor | None = None,     # [B, T, 16]
    ) -> dict[str, torch.Tensor]:
        b, t, k, _ = player_feat.shape
        pf = self.player_enc(player_feat).reshape(b * t, k, 64)
        pf_ctx, _ = self.player_attn(pf, pf, pf, need_weights=False)
        pf_ctx = pf_ctx.reshape(b, t, k, 64)
        pooled_p = pf_ctx.mean(dim=2)  # [B, T, 64]

        if visual_feat is None:
            vf = ball_feat.new_zeros((b, t, 64))
        else:
            vf = self.visual_proj(visual_feat)
        if hud_feat is None:
            hf = ball_feat.new_zeros((b, t, 16))
        else:
            hf = hud_feat

        x = self.in_proj(torch.cat([ball_feat, pooled_p, vf, hf], dim=-1))
        x = self.tcn(x.transpose(1, 2)).transpose(1, 2)
        h = self.transformer(x)

        temp = self.temperature.clamp(min=0.25, max=4.0)
        poss = self.poss_head(h) / temp[0]
        act = self.action_head(h) / temp[1]
        out = self.outcome_head(h) / temp[2]

        q_actor, q_target = self.pointer_proj(h).chunk(2, dim=-1)  # each [B, T, 64]
        actor_logits = torch.einsum("btd,btkd->btk", q_actor, pf_ctx) / 8.0
        target_logits = torch.einsum("btd,btkd->btk", q_target, pf_ctx) / 8.0
        return {
            "possession_logits": poss,
            "action_logits": act,
            "outcome_logits": out,
            "actor_logits": actor_logits,
            "target_logits": target_logits,
        }


def build_relational_features(
    track,
    *,
    power_fill: np.ndarray | None = None,
    audio_cues=None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Build vectorized 6 Hz `[T, 10]` ball, `[T, 8, 12]` player, `[T, 16]` HUD, and `[T, 8]` slot indices."""
    xy = np.nan_to_num(track.xy.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)  # [T, 23, 2]
    z = np.nan_to_num(track.z.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0)    # [T]
    sup = track.supported.astype(np.float32)
    n = len(xy)
    dt = np.maximum(np.r_[1.0 / 6.0, np.diff(track.time.astype(np.float32))], 0.05)

    # Ball velocity & acceleration
    bxy = xy[:, 22, :]
    bvel = np.vstack([np.zeros((1, 2), np.float32), np.diff(bxy, axis=0)]) / dt[:, None]
    bvel = np.clip(bvel, -45.0, 45.0)
    bspeed = np.linalg.norm(bvel, axis=1)
    bacc = np.r_[0.0, np.diff(bspeed)] / dt
    dist_g0 = np.hypot(bxy[:, 0], bxy[:, 1] - 34.0)
    dist_g1 = np.hypot(105.0 - bxy[:, 0], bxy[:, 1] - 34.0)

    ball_feat = np.column_stack([
        bxy[:, 0] / 105.0,
        bxy[:, 1] / 68.0,
        np.nan_to_num(z, nan=0.0) / 8.0,
        bvel[:, 0] / 30.0,
        bvel[:, 1] / 30.0,
        bspeed / 35.0,
        np.clip(bacc, -60.0, 60.0) / 40.0,
        np.minimum(dist_g0, dist_g1) / 60.0,
        sup[:, 22],
        track.live.astype(np.float32),
    ]).astype(np.float32)

    # Player velocities and 8-nearest selection (4 per team)
    pxy = xy[:, :22, :]
    pvel = np.concatenate([np.zeros((1, 22, 2), np.float32), np.diff(pxy, axis=0)], axis=0) / dt[:, None, None]
    pvel = np.clip(pvel, -12.0, 12.0)

    delta = pxy - bxy[:, None, :]
    dist = np.linalg.norm(delta, axis=-1)
    dist_masked = np.where(sup[:, :22] > 0.5, dist, 999.0)

    nearest_slots = np.zeros((n, 8), dtype=np.int16)
    for side in (0, 1):
        sub = dist_masked[:, side * 11:(side + 1) * 11]
        order = np.argsort(sub, axis=1)[:, :4] + side * 11
        nearest_slots[:, side * 4:(side + 1) * 4] = order

    t_idx = np.arange(n)[:, None]
    sel_d = delta[t_idx, nearest_slots]               # [T, 8, 2]
    sel_v = pvel[t_idx, nearest_slots]                # [T, 8, 2]
    sel_dist = np.linalg.norm(sel_d, axis=-1)         # [T, 8]
    sel_sup = sup[t_idx, nearest_slots]               # [T, 8]
    rel_v = sel_v - bvel[:, None, :]
    closing = -(sel_d * sel_v).sum(axis=-1) / np.maximum(sel_dist, 0.5)
    side_flag = (nearest_slots >= 11).astype(np.float32)
    # Deepest player proxy for GK flag
    gk_proxy = ((pxy[t_idx, nearest_slots, 0] < 12.0) | (pxy[t_idx, nearest_slots, 0] > 93.0)).astype(np.float32)

    player_feat = np.stack([
        sel_d[:, :, 0] / 25.0,
        sel_d[:, :, 1] / 25.0,
        sel_dist / 30.0,
        sel_v[:, :, 0] / 10.0,
        sel_v[:, :, 1] / 10.0,
        rel_v[:, :, 0] / 25.0,
        rel_v[:, :, 1] / 25.0,
        closing / 10.0,
        side_flag,
        gk_proxy,
        sel_sup,
        (sel_dist < 2.5).astype(np.float32),
    ], axis=-1).astype(np.float32)

    hud_feat = np.zeros((n, 16), dtype=np.float32)
    hud_feat[:, 0] = track.live.astype(np.float32)
    hud_feat[:, 1] = track.boundaries.astype(np.float32)
    if power_fill is not None and len(power_fill) > 0:
        # Downsample 30 Hz power_fill [M, 2] to 6 Hz max + release delta
        m = min(len(power_fill), n * 5)
        pf = power_fill[:m].astype(np.float32)
        pad = (n * 5) - m
        if pad > 0:
            pf = np.vstack([pf, np.zeros((pad, 2), np.float32)])
        pf5 = pf.reshape(n, 5, 2)
        hud_feat[:, 2:4] = pf5.max(axis=1)
        hud_feat[:, 4:6] = np.maximum(0.0, pf5.max(axis=1) - pf5[:, -1, :])
    if audio_cues is not None and getattr(audio_cues, "available", False):
        k = min(n, len(audio_cues.whistle_prob))
        hud_feat[:k, 6] = audio_cues.whistle_prob[:k].astype(np.float32)
        hud_feat[:k, 7] = audio_cues.roar_prob[:k].astype(np.float32)
        hud_feat[:k, 8] = audio_cues.thud_prob[:k].astype(np.float32)

    return ball_feat, player_feat, hud_feat, nearest_slots


@dataclass(frozen=True)
class SpottedEvent:
    tick: int
    action: str
    outcome: str
    actor_slot: int
    target_slot: int | None
    confidence: float
    outcome_conf: float


def decode_spotted_events(
    outputs: dict[str, torch.Tensor],
    nearest_slots: np.ndarray,
    valid_mask: np.ndarray,
    *,
    min_action_conf: float = 0.55,
    nms_ticks: int = 4,
) -> list[SpottedEvent]:
    """Decode calibrated EventSpotter-v4 logits into non-overlapping typed events."""
    act_p = outputs["action_logits"][0].softmax(dim=-1).detach().cpu().numpy()
    out_p = outputs["outcome_logits"][0].softmax(dim=-1).detach().cpu().numpy()
    actor_i = outputs["actor_logits"][0].argmax(dim=-1).detach().cpu().numpy()
    target_i = outputs["target_logits"][0].argmax(dim=-1).detach().cpu().numpy()

    best_cls = act_p[:, 1:].argmax(axis=-1) + 1
    best_conf = act_p[np.arange(len(act_p)), best_cls]
    candidates = np.flatnonzero((best_conf >= min_action_conf) & valid_mask)
    # Non-maximum suppression by descending confidence
    order = candidates[np.argsort(best_conf[candidates])[::-1]]
    taken = np.zeros(len(act_p), dtype=bool)
    events: list[SpottedEvent] = []
    for t in order:
        if taken[max(0, t - nms_ticks):min(len(taken), t + nms_ticks + 1)].any():
            continue
        taken[t] = True
        cls_id = int(best_cls[t])
        out_id = int(out_p[t].argmax())
        a_slot = int(nearest_slots[t, int(actor_i[t])])
        t_slot = int(nearest_slots[t, int(target_i[t])])
        events.append(
            SpottedEvent(
                tick=int(t),
                action=ACTION_CLASSES[cls_id],
                outcome=OUTCOME_CLASSES[out_id],
                actor_slot=a_slot,
                target_slot=None if t_slot == a_slot else t_slot,
                confidence=round(float(best_conf[t]), 4),
                outcome_conf=round(float(out_p[t, out_id]), 4),
            )
        )
    events.sort(key=lambda e: e.tick)
    return events
