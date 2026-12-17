"""Versioned, non-executable track storage shared by the solver and native audit.

Coordinates are world metres. Full and inferred support are separate concepts.
Code 7 is a display reference, never a measurement. Existing v2 evidence
remains immutable and controls which observations may receive individual credit.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import zipfile

import numpy as np

DIRECT = (1, 3, 4)
ABSENT, RADAR, INFERRED, PEER, CAMERA, BRIDGE, ESTIMATE, REFERENCE = range(8)
LIVE, CUT, STOP, AIR, CAMERA_OK, DISPUTE, RESTART, PHASE = (1,2,4,8,16,32,64,128)
ORIGIN = np.array([14.,11.])
SCALE = np.array([105/194,68/106])
CENTRE = np.array([52.5,34.])
UNITS = 500
VERSION = 3
MAX_TICKS = 100_000
# A player-only repair record. The original observation was a grey reference,
# so neither endpoint is an interpolation anchor. Both are stored as -1.
GOAL_MARKER = 16
CORNER_FOOT = 17
TERMINAL_PLAYERS = (GOAL_MARKER, CORNER_FOOT)


def checksum(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def deltas(x):
    return np.diff(x, axis=0, prepend=np.zeros_like(x[:1])).T.copy()


def undiff(x):
    return np.cumsum(x.T, axis=0, dtype=x.dtype)


@dataclass
class Timeline:
    meta: dict
    pts: np.ndarray
    flags: np.ndarray
    xy: np.ndarray
    source: np.ndarray
    z: np.ndarray
    camera: np.ndarray
    disputes: np.ndarray
    sigma: np.ndarray
    repairs: list = field(default_factory=list)
    yaw: np.ndarray | None = None

    def pose(self, ticks=None):
        """Read a scalar or vector of camera poses for image projection."""
        camera = self.camera if ticks is None else self.camera[ticks]
        if self.yaw is None:
            return camera
        from .rotation import expand
        return expand(self, camera, ticks)

    def copy_camera(self, previous, first, last):
        """Keep the original rotation and pose on the same side of each seam."""
        region = slice(first, last)
        self.camera[region] = previous.camera[region]
        if self.yaw is None and previous.yaw is None:
            return
        if self.yaw is None:
            self.yaw = np.zeros(len(self.pts), np.float32)
        self.yaw[region] = 0. if previous.yaw is None else previous.yaw[region]
        if not self.yaw.any():
            self.yaw = None

    @classmethod
    def empty(cls, mid, pts, timebase, **meta):
        n = len(pts)
        if not 0 < n <= MAX_TICKS:
            raise ValueError("Invalid timeline size")
        return cls(dict(meta, version=VERSION, match_id=int(mid), timebase=list(timebase)),
                   np.asarray(pts,dtype=np.int64), np.zeros(n,np.uint8),
                   np.full((n,23,2),np.nan,np.float32), np.zeros((n,23),np.uint8),
                   np.full(n,np.nan,np.float32), np.full((n,6),np.nan,np.float32),
                   np.zeros(n,np.uint32), np.zeros((n,23),np.uint8))

    @property
    def live(self):
        return (self.flags & LIVE) != 0

    @property
    def blocked(self):
        return ~self.live | ((self.flags & (STOP|RESTART|PHASE)) != 0)

    @property
    def direct(self):
        return np.isin(self.source, DIRECT)

    @property
    def supported(self):
        return (self.source > ABSENT) & (self.source < REFERENCE)

    @property
    def terminal_players(self):
        """Return the [tick, player] map of observations reserved for replay."""
        marked = np.zeros((len(self.pts), 22), bool)
        for slot, start, end, left, right, method in self.repairs:
            if method not in TERMINAL_PLAYERS:
                continue
            if (not 0 <= slot < 22 or not 0 <= start < end <= len(self.pts)
                    or left != -1 or right != -1 or marked[start:end, slot].any()):
                raise ValueError("Invalid terminal player provenance")
            marked[start:end, slot] = True
        return marked

    @property
    def identity_supported(self):
        """Support available before the optional display-only recovery."""
        support = self.supported
        support[:, :22] &= ~self.terminal_players
        return support

    def analysis_view(self):
        """Hide late observations from all physical and identity decisions.

        Immutable source timing, camera and ball data can be shared. Restore
        each affected player's grey display reference from the independent
        track on that shot, using the same interpolation as the renderer.
        No observed or estimated position outside the mask is changed.
        """
        from copy import copy

        if not any(row[-1] in TERMINAL_PLAYERS for row in self.repairs):
            return self
        tick, slot = np.nonzero(self.terminal_players)
        result = copy(self)
        result.source = self.source.copy()
        result.xy = self.xy.copy()
        result.sigma = self.sigma.copy()
        result.disputes = self.disputes.copy()
        result.repairs = [row for row in self.repairs if row[-1] not in TERMINAL_PLAYERS]
        result.source[tick, slot] = REFERENCE
        result.sigma[tick, slot] = 255
        np.bitwise_and.at(result.disputes, tick, ~(np.uint32(1) << slot.astype(np.uint32)))

        bounds = np.r_[np.flatnonzero(self.boundaries), len(self.pts)]
        shot = np.searchsorted(bounds, tick, side="right") - 1
        groups = shot * 22 + slot
        support = result.supported
        for key in np.unique(groups):
            i, j = divmod(int(key), 22)
            a, b = bounds[i:i+2]
            where = tick[groups == key]
            keep = np.flatnonzero(support[a:b, j]) + a
            if not len(keep):
                # A subsequent correction can remove the only flank.
                result.source[where, j] = ABSENT
                result.xy[where, j] = np.nan
                continue
            for axis in (0, 1):
                result.xy[where, j, axis] = np.interp(where, keep, self.xy[keep, j, axis])
        return result

    @property
    def ball_disputed(self):
        return (self.disputes & (1 << 22)) != 0

    @property
    def contact_blocked(self):
        """Ground possession needs independent support at each contact.

        A supported flight can connect two contacts. It cannot itself stand
        in for a controlled touch or bridge competing holders.
        """
        return (self.blocked | self.ball_disputed | ~self.supported[:,22]
                | ((self.flags & AIR) != 0) | (self.z > .60))

    @property
    def time(self):
        num, den = self.meta["timebase"]
        return (self.pts - self.meta.get("origin_pts",self.pts[0])) * (num / den)

    @property
    def boundaries(self):
        live = self.live
        result = ~live | ((self.flags & CUT) != 0)
        result[1:] |= ~live[:-1] | (np.diff(self.time) > .36)
        result[0] = True
        return result

    @property
    def missing_kicker(self):
        """A separately observed corner taker rules out a complete player set."""
        from .corner_audit import mask
        return mask(self)

    def summary(self):
        supported = self.supported
        mask = self.live
        conflict = self.missing_kicker
        eligible = mask & ~conflict
        full = eligible & supported.all(1)
        direct = eligible & self.direct.all(1)
        prev = supported[:-1] & supported[1:] & (~self.boundaries[1:,None])
        d = np.linalg.norm(np.diff(self.xy,axis=0),axis=-1)
        jumps = (d > np.array([3.]*22+[7.401])) & prev
        missing = mask & ~full
        ranges = np.diff(np.r_[False,missing,False].astype(np.int8))
        lengths = np.flatnonzero(ranges == -1) - np.flatnonzero(ranges == 1)
        return dict(match_id=self.meta["match_id"], ticks=len(mask), live=int(mask.sum()),
                    supported=int(full.sum()), direct=int(direct.sum()),
                    players=int((eligible & supported[:,:22].all(1)).sum()),
                    ball=int((mask & supported[:,22]).sum()),
                    player_jumps=int(jumps[:,:22].sum()), ball_jumps=int(jumps[:,22].sum()),
                    missing=int(missing.sum()), interruptions=len(lengths),
                    longest=int(lengths.max(initial=0)), repair_points=len(self.repairs),
                    **({"corner_conflicts": int(conflict.sum())} if conflict.any() else {}))

    def validate(self):
        n = len(self.pts)
        if self.meta["version"] != VERSION or not (0 < n <= MAX_TICKS):
            raise ValueError("Invalid timeline version or size")
        if (len(self.meta["timebase"]) != 2 or min(self.meta["timebase"]) <= 0 or
                np.any(np.diff(self.pts) <= 0)):
            raise ValueError("Invalid timeline clock")
        if (self.flags.shape != (n,) or self.xy.shape != (n,23,2) or
                self.source.shape != (n,23) or self.z.shape != (n,) or
                self.camera.shape != (n,6) or self.disputes.shape != (n,) or
                self.sigma.shape != self.source.shape):
            raise ValueError("Broken track dimensions")
        recorded = self.source > 0
        if np.any(self.source > REFERENCE) or np.any(recorded & ~self.live[:,None]):
            raise ValueError("Invalid evidence state")
        xy = self.xy[recorded]
        if not np.isfinite(xy).all() or np.max(np.abs(xy-CENTRE),initial=0)*UNITS >= 32767:
            raise ValueError("Out-of-range coordinates")
        if np.isinf(self.z).any() or np.nanmax(abs(self.z),initial=0) > 40:
            raise ValueError("Out-of-range height")
        if not np.isfinite(self.camera[(self.flags & CAMERA_OK) != 0]).all():
            raise ValueError("Invalid camera pose")
        if self.yaw is not None:
            from .rotation import validate
            validate(self.yaw, self.camera, self.live & ((self.flags & CAMERA_OK) != 0))
        if "corner_setups" in self.meta:
            from .corner_sites import holds
            holds(self)
        if "corner_conflicts" in self.meta:
            from .corner_audit import rows
            rows(self)
        if any(row[-1] in TERMINAL_PLAYERS for row in self.repairs):
            tick, slot = np.nonzero(self.terminal_players)
            if not ((self.disputes[tick] >> slot) & 1).all():
                raise ValueError("Terminal player must remain disputed")
            for j, a, b, _, _, method in self.repairs:
                if method == GOAL_MARKER and np.any(self.source[a:b, j] != RADAR):
                    raise ValueError("Terminal goal marker requires a radar measurement")
                if method == CORNER_FOOT and (np.any(self.source[a:b, j] != CAMERA)
                        or not np.all((self.flags[a:b] & (CAMERA_OK | STOP | RESTART))
                                      == (CAMERA_OK | STOP | RESTART))):
                    raise ValueError("Terminal corner player requires camera and restart evidence")
        return self

    def arrays(self):
        self.validate()
        raw = np.where(self.source[:,:,None] > 0, self.xy - CENTRE, 0)
        xy = np.rint(raw * UNITS).astype("<i2")
        height = np.where(np.isfinite(self.z),np.rint(self.z * 100),-32768).astype("<i2")
        result = dict(meta=np.frombuffer(json.dumps(self.meta,allow_nan=False,sort_keys=True,
                                                    separators=(",",":")).encode(),np.uint8),
                    pts=deltas(self.pts.astype("<i8")), flags=self.flags.astype("u1"),
                    xy=deltas(xy), source=self.source.T.astype("u1"), z=height,
                    camera=self.camera.T.astype("<f4"), disputes=self.disputes.astype("<u4"),
                    sigma=self.sigma.T.astype("u1"),
                    repairs=np.asarray(self.repairs,dtype="<i4").reshape(-1,6))
        if self.yaw is not None:
            from .rotation import encode
            sparse = encode(self.yaw)
            if len(sparse):
                result["yaw"] = sparse
        return result

    def save(self, path):
        target = Path(path)
        target.parent.mkdir(parents=True,exist_ok=True)
        fd, tmp = tempfile.mkstemp(suffix=".partial",dir=target.parent)
        try:
            with os.fdopen(fd,"wb") as file:
                # A fixed ZIP timestamp makes the bytes reproducible across runs.
                with zipfile.ZipFile(file,"w",compression=zipfile.ZIP_DEFLATED) as z:
                    for name, a in self.arrays().items():
                        block = io.BytesIO()
                        np.lib.format.write_array(block,np.ascontiguousarray(a),allow_pickle=False)
                        z.writestr(zipfile.ZipInfo(name+".npy"),block.getvalue(),
                                   compress_type=zipfile.ZIP_DEFLATED,compresslevel=3)
                file.flush()
                os.fsync(file.fileno())
            digest = checksum(tmp)
            if target.exists() and checksum(target) != digest:
                raise FileExistsError("A different revision already owns this timeline")
            if not target.exists():
                os.replace(tmp,target)
            return digest
        finally:
            Path(tmp).unlink(missing_ok=True)

    @classmethod
    def load(cls, path, expected=None):
        if expected and checksum(path) != expected:
            raise ValueError("Timeline checksum mismatch")
        with zipfile.ZipFile(path) as z:
            files = z.namelist()
            required = {f"{key}.npy" for key in ("meta", "pts", "flags", "xy", "source",
                                                "z", "camera", "disputes", "sigma", "repairs")}
            if (len(files) != len(set(files)) or set(files) not in (required, required | {"yaw.npy"})
                    or sum(x.file_size for x in z.infolist()) > 64 << 20):
                raise ValueError("Invalid track archive")
        with np.load(path,allow_pickle=False) as data:
            meta = json.loads(data["meta"].tobytes())
            source = data["source"].T.copy()
            xy = (undiff(data["xy"]).astype(np.float32)/UNITS + CENTRE).astype(np.float32)
            xy[source == 0] = np.nan
            height = data["z"]
            z = np.where(height == -32768,np.nan,height.astype(np.float32)/100)
            result = cls(meta,undiff(data["pts"]),data["flags"],xy,source,z,data["camera"].T.copy(),
                         data["disputes"],data["sigma"].T.copy(),data["repairs"].tolist())
            if "yaw.npy" in files:
                from .rotation import decode
                if not 0 < len(result.pts) <= MAX_TICKS:
                    raise ValueError("Invalid timeline size")
                result.yaw = decode(data["yaw"], len(result.pts))
        return result.validate()


def from_legacy(d):
    """Losslessly preserve legacy support, cuts, identity disputes and air flags.

    The legacy video clock was sampled. Give it its actual 6 Hz rational grid.
    Never claim that those grid timestamps came from decoding the source.
    """
    rows, hz = d["frames"], int(d["fps"])
    if hz != 6:
        raise ValueError("Unexpected legacy grid")
    track = Timeline.empty(d["id"],np.arange(len(rows)),(1,hz),grid_hz=hz,
                           clock="legacy_grid",start_us=round(d.get("start",0)*1e6),
                           vod=str(d.get("vod") or ""),origin_pts=0)
    model = d.get("projection_model") or {}
    for i, f in enumerate(rows):
        if not f["live"]:
            continue
        flags = LIVE
        for key, bit in (("cut", CUT),("stop", STOP),("restart",RESTART),
                         ("review_phase",PHASE),("track_dispute",DISPUTE)):
            if f.get(key):
                flags |= bit
        if f.get("throw_fit") or f.get("net_fit"):
            flags |= STOP
        for j in f.get("track_dispute",()):
            if 0 <= int(j) < 23:
                track.disputes[i] |= (1 << int(j))
        fly = f.get("flight3d") or {}
        if fly.get("z") is not None:
            track.z[i] = float(fly["z"])
            if track.z[i] > .6:
                flags |= AIR
        pose = f.get("camera_pose")
        if pose and len(pose) == 4 and model.get("lens") and model.get("ratio"):
            track.camera[i] = (*pose,model["lens"],model["ratio"])
            flags |= CAMERA_OK
        track.flags[i] = flags
        for offset, key in ((0,"team"), (11,"other")):
            if len(f[key]) != 11:
                raise ValueError(f"Unordered legacy slots at tick {i}")
            for j,p in enumerate(f[key],offset):
                track.xy[i,j] = p[1:3]
                track.source[i,j] = p[3]
        if f.get("ball"):
            track.xy[i,22] = f["ball"][:2]
            track.source[i,22] = f["ball"][2]
    track.xy[:] = (track.xy - ORIGIN) * SCALE
    return track.validate()
