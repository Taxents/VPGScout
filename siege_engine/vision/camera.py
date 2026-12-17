"""Conservative fifteen-second orientation check before dense work."""
from dataclasses import asdict, dataclass
import time

import cv2
import numpy as np


@dataclass(frozen=True)
class Screen:
    state: str
    frames: int
    end_on: int
    broadcast: int
    active: int
    median_grass: float
    elapsed: float


def evidence(rgb):
    """Count only strong geometry. A missing HUD or a single replay is inconclusive."""
    small = cv2.resize(rgb, (320,180), interpolation=cv2.INTER_AREA)
    h, s, v = cv2.split(cv2.cvtColor(small, cv2.COLOR_RGB2HSV))
    green = (h >= 26) & (h <= 84) & (s >= 42) & (v >= 30)
    turf = green[48:142, 20:300].mean()
    top = green[20:40, 50:270].mean()
    far = green[42:60, 106:214].mean()
    middle = green[70:113, 90:230].mean()
    flanks = (green[43:57, 14:67].mean(), green[43:57, 253:306].mean())
    sides = max(flanks)
    # Net strands have much higher local frequency near the bottom centre
    # than a translucent map, even in a compressed keeper broadcast.
    value = v[123:172, 92:228].astype(np.int16)
    horizontal = np.abs(np.diff(value, axis=1))
    mesh = np.mean(horizontal > 24)
    active = turf >= .44 and middle >= .52
    behind_goal = False
    if active and top < .14 and sides < .38:
        # A keeper pan puts the vanishing point off centre. In this case
        # one side of the stands shows more grass. Require the second set
        # of net strands independently before accepting the oblique view.
        crossed = (np.mean(np.abs(np.diff(value, axis=0)) > 24) > .085
                   and mesh > .025 and np.mean(horizontal > 12) > .095)
        behind_goal = ((far > sides + .17 and mesh > .062)
                       or (far > min(flanks) + .17 and crossed))
    side_view = active and top > .50 and far > .60 and sides > .48
    return float(turf), int(active), int(behind_goal), int(side_view)


def classify(rows, elapsed=0.):
    if not rows:
        return Screen("uncertain", 0, 0, 0, 0, 0, elapsed)
    grass, active, end, side = np.asarray(rows).T
    enough = active.sum() >= 10
    state = "uncertain"
    if enough and end.sum() >= max(9, .62 * active.sum()) and side.sum() < 3:
        state = "unsupported"
    elif enough and side.sum() >= max(8, .45 * active.sum()) and end.sum() < 4:
        state = "eligible"
    return Screen(state, len(rows), int(end.sum()), int(side.sum()), int(active.sum()),
                  round(float(np.median(grass)), 3), round(elapsed, 4))


def screen(src, *, start=None, end=None, pulse=lambda: None):
    from .decoder import frames
    t = time.monotonic()
    rows = [evidence(item.rgb) for item in
            frames(src, hz=2, start=start, end=end, pulse=pulse)]
    return classify(rows, time.monotonic() - t)


def public(vod, match_start, *, base=None, catalog=None, pulse=lambda: None, duration=1020, pieces=None):
    from siege_engine.media.public_vod import recording
    # Existing verified ranges include the lead-in to kickoff.
    anchor = max(0, min(29, duration - 15))
    started = time.monotonic()
    with recording(vod, match_start + anchor, min(15, duration), base=base, catalog=catalog,
                   pulse=pulse, pieces=pieces, retain=True) as r:
        result = screen(r.src, start=r.start, end=r.end, pulse=pulse)
    return Screen(**{**asdict(result), "elapsed": round(time.monotonic() - started, 4)})
