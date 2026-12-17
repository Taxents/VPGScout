"""Remove fully occluded camera candidates from player fitting only.

Raw acquisition banks remain immutable. A detected streamer panel provides
no evidence for an on-pitch player, team, trajectory or missing location.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
import numpy as np

from ..vision.observations import Observations


@dataclass
class _PlayerView(Observations):
    """Ephemeral. Shared raw arrays are never changed by screening."""

    _original: Observations = field(kw_only=True, repr=False, compare=False)
    _screened_track: object = field(kw_only=True, repr=False, compare=False)

    def save(self, path):
        raise ValueError("A screened player view cannot replace its source")


def in_panel(boxes, x, y):
    """Test 960×540 image points, allowing for edge quantization."""
    if boxes.shape[-1:] != (4,) or boxes.dtype != np.uint16:
        raise ValueError("Invalid image panel bounds")
    left, top, right, bottom = np.moveaxis(boxes.astype(np.float32), -1, 0)
    return ((x > left+4.) & (x < right-4.) & (y > top+4.) & (y < bottom-4.))


def hidden(boxes, bodies):
    """Exclude only entire detections inside the opaque panel interior.

    Preserve boundary feet, partially visible bodies and adjacent arrows.
    These boxes refer to the current exposure and the original camera grid.
    """
    if (bodies.ndim != 3 or bodies.shape[2] < 4 or boxes.shape != (len(bodies), 4)
            or boxes.dtype != np.uint16):
        raise ValueError("Unaligned camera panel and player detections")
    left, top, right, bottom = boxes.astype(np.float32).T[:, :, None]
    x, y, h, q = bodies[:, :, :4].transpose(2, 0, 1)
    radius = .35*h
    return ((q > 0) & (h > 0) & (x-radius > left+4.) & (x+radius < right-4.)
            & (y-h > top+4.) & (y < bottom-4.))


def _extra(obs, track):
    """Only between identical measured panels on one unbroken real clock."""
    feet = obs.contact_feet
    if feet is None or track is None or len(obs.live) < 2:
        return None
    if (len(track.pts) != len(obs.live)
            or track.meta["match_id"] != obs.meta["match_id"]
            or tuple(track.meta["timebase"]) != tuple(obs.meta["timebase"])):
        raise ValueError("Unbound camera panel clock")
    boxes = obs.image_panels
    common = boxes.any(1) & obs.live & ~track.blocked & (track.pts == obs.pts[2::5])
    steady = (common[:-1] & common[1:] & ~obs.cut[1:] & ~track.boundaries[1:]
              & np.all(boxes[:-1] == boxes[1:], axis=1))
    # Every original sample from one central exposure through the next
    # must exist, in order, and be separated by a plausible frame time.
    samples = np.lib.stride_tricks.sliding_window_view(obs.pts[2:], 6)[::5]
    num, den = obs.meta["timebase"]
    elapsed = np.diff(samples.astype(np.float64), axis=1)*(num/den)
    steady &= ((samples != np.iinfo(np.int64).min).all(1)
               & ((elapsed >= .012) & (elapsed <= .055)).all(1)
               & (np.abs(elapsed.sum(1)-1/6) <= .028))
    if not steady.any():
        return None
    obs._check_feet()
    indices = np.flatnonzero(steady)
    between = (5*indices[:, None] + np.arange(3, 7)).ravel()
    mask = hidden(boxes[indices].repeat(4, axis=0), feet[between])
    if not mask.any():
        return None
    result = feet.copy()
    row, col = np.where(mask)
    result[between[row], col] = 0
    return result


def screened(obs, track=None):
    """Return an idempotent player view. Sealed raw banks stay unchanged."""
    if isinstance(obs, _PlayerView):
        if track is None or obs._screened_track is track:
            return obs
        obs = obs._original
    if not hasattr(obs, "image_panels"):
        return obs
    obs._check_image_panels()
    if obs.image_panels is None or not obs.image_panels.any():
        return obs
    drop = hidden(obs.image_panels, obs.bodies)
    markers = obs.markers
    if markers is not None:
        obscured = in_panel(obs.image_panels[:, None], markers[:, :, 0], markers[:, :, 1])
        obscured = drop | (obscured & (markers[:, :, 3] > 0))
    extra = _extra(obs, track)
    if not drop.any() and (markers is None or not obscured.any()) and extra is None:
        return obs
    view = _PlayerView(**{f.name: getattr(obs, f.name) for f in fields(Observations)},
                       _original=obs, _screened_track=track)
    view.bodies = obs.bodies.copy()
    view.bodies[drop] = 0
    if markers is not None:
        view.markers = markers.copy()
        view.markers[obscured] = 0
    if extra is not None:
        view.contact_feet = extra
    return view
