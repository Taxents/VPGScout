"""Clock-bound numerical measurements shared by CPU replay and device extraction.

There is no image archive here. A measurement batch may be regenerated from a
verified source. Only timelines, typed events and proof references are durable.
"""
from __future__ import annotations

from dataclasses import dataclass
import gzip
import hashlib
import json
from pathlib import Path
import numpy as np


def status_rows(rows,n):
    """Keep only the numeric, source-bound evidence of a HUD status reading."""
    if not isinstance(rows,list) or len(rows)>2*n:
        raise ValueError("Invalid status panel input")
    seen=set()
    for r in rows:
        if (not isinstance(r,dict) or set(r)!={"tick","side","uid","number","q"}
                or any(type(r[k]) is not int for k in ("tick","side","uid","number"))
                or not 0<=r["tick"]<n or r["side"] not in (0,1)
                or r["uid"]<=0 or not 0<=r["number"]<=99
                or type(r["q"]) not in (float,int) or not 0<=r["q"]<=1
                or (r["tick"],r["side"]) in seen):
            raise ValueError("Invalid or conflicting status panel observation")
        seen.add((r["tick"],r["side"]))
    return rows


@dataclass
class Observations:
    meta: dict
    pts: np.ndarray              # [N*5] original presentation clock, INT64_MIN if absent
    live: np.ndarray             # [N] eligible for analysis
    cut: np.ndarray              # [N] break before row
    bodies: np.ndarray           # [N,32,7] image feet, height, q, median BGR
    radar: np.ndarray            # [N,48,5] byte x,y and circle,triangle,ball confidence
    ball: np.ndarray             # [N*5,8,3] image x,y,confidence
    lines: np.ndarray            # [N,24,4] image endpoints
    reads: list                  # tick, measured xy, account, score, cue kind
    markers: np.ndarray | None = None  # optional [N,32,7] pointer x,y,class,q,BGR
    motion: np.ndarray | None = None   # [N,4] static-field dx,dy,inliers,residual at 960x540
    edge_ball: np.ndarray | None = None  # [N,6,3] outside field, HUD x,y,p. Restart evidence only.
    cross_ball: np.ndarray | None = None  # [5N,6,6] registered HUD cross candidates at 30 Hz
    glyphs: np.ndarray | None = None   # [N,16,4] auxiliary player markers, x,y,side,score
    contact_feet: np.ndarray | None = None  # [5N,8,4] true inter-tick x,y,h,q near the ball
    keeper_marks: np.ndarray | None = None  # [N,2,5] left/right HUD symbols, no role or team assigned
    landing_marks: np.ndarray | None = None  # [N,3,3] pitch reticles, never observed ball centres
    image_panels: np.ndarray | None = None  # [N,4] half-open rectangle on the native 960×540 detector grid
    ball_shadows: np.ndarray | None = None  # [N,8,6,4] observed dark turf spots per camera ray

    def _check_shadows(self, *, seal=False):
        """Check each spot against its selected ray, exact clock and capture."""
        from .ball_shadows import VERSION

        rows = self.ball_shadows
        parts = self.meta.get("segments", ())
        if rows is None:
            if "ball_shadows" in self.meta or any("ball_shadows" in p["meta"] for p in parts):
                raise ValueError("Missing versioned ball shadow bank")
            return
        expected = {"reader": VERSION}
        info = self.meta.get("ball_shadows")
        if seal and info != expected:
            raise ValueError("Cannot reseal or change ball shadow readers")
        header = {k: self.meta.get(k) for k in ("match_id", "clock", "origin_pts", "end_pts",
                                                  "timebase", "layout", "width", "height", "model")}
        header.update(reader=VERSION, parts=[])
        for p in parts:
            part = p["meta"].get("ball_shadows")
            if (not isinstance(part, dict) or part.get("reader") != VERSION
                    or not isinstance(part.get("binding"), str) or len(part["binding"]) != 64
                    or any(ch not in "0123456789abcdef" for ch in part["binding"])):
                raise ValueError("Different ball shadow readers across recordings")
            header["parts"].append((p["source"], p["base"], p["scale"], p["tick"],
                                    p["count"], p.get("first_cut"), part["binding"]))
        h = hashlib.sha256(json.dumps(header, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())
        n = len(self.live)
        for array, dtype, shape in ((self.pts, np.int64, (5*n,)), (self.live, np.bool_, (n,)),
                                    (self.cut, np.bool_, (n,)), (self.ball, np.float32, (5*n, 8, 3)),
                                    (rows, np.float32, (n, 8, 6, 4))):
            if not isinstance(array, np.ndarray) or array.dtype != dtype or array.shape != shape:
                raise ValueError("Invalid ball shadow dependencies")
            h.update(f"{array.dtype.str}:{shape}".encode())
            h.update(np.ascontiguousarray(array).view(np.uint8))
        expected["binding"] = h.hexdigest()
        if not seal and info != expected:
            raise ValueError("Stale or unversioned ball shadow bank")
        if (not np.isfinite(rows).all() or np.any((rows[..., 3] == 0) & rows[..., :3].any(3))
                or (np.diff(rows[..., 3], axis=2) > 0).any()):
            raise ValueError("Invalid ball shadow candidates")
        t, j, k = np.nonzero(rows[..., 3])
        x, y, contrast, fit = rows[t, j, k].T
        u, v, q = self.ball[5*t+2, j].T
        if (not self.live[t].all() or (self.pts[5*t+2] == np.iinfo(np.int64).min).any()
                or not np.isfinite(self.ball[5*t+2, j]).all()
                or ((q <= .18) | (q > 1.) | (u < 0.) | (u >= 960.) | (v < 0.) | (v >= 540.)
                    | (x < 0.) | (x >= 960.) | (y <= v+4.) | (y >= 540.)
                    | (contrast <= 0.) | (contrast >= 1.) | (fit <= 0.) | (fit > 1.)).any()
                or (abs(x - u - (480. - u) * (y - v) / (5400. - v)) > 5.5).any()):
            raise ValueError("Unbound or implausible ball shadow")
        if seal:
            self.meta["ball_shadows"] = expected

    def seal_shadows(self):
        """Bind once, after appearance selection and final clock correction."""
        self._check_shadows(seal=True)

    def _check_image_panels(self, *, seal=False):
        """Bind obstructions to the original exposures, including half joins."""
        rows=self.image_panels
        enabled=rows is not None
        parts=self.meta.get("segments",())
        if not enabled:
            if "image_panels" in self.meta or any("image_panels" in p["meta"] for p in parts):
                raise ValueError("Missing versioned image panel bank")
            return
        from .panels import VERSION
        info=self.meta.get("image_panels")
        expected={"reader":VERSION}
        if seal and info!=expected:
            raise ValueError("Cannot reseal or change image panel readers")
        header={k:self.meta.get(k) for k in ("match_id","clock","origin_pts","end_pts","timebase",
                                              "layout","width","height")}
        header.update(reader=VERSION,parts=[])
        for p in parts:
            part=p["meta"].get("image_panels")
            if (not isinstance(part,dict) or part.get("reader")!=VERSION
                    or not isinstance(part.get("binding"),str) or len(part["binding"])!=64):
                raise ValueError("Different image panel readers across recordings")
            header["parts"].append((p["source"],p["base"],p["scale"],p["tick"],
                                    p["count"],p.get("first_cut"),part["binding"]))
        digest=hashlib.sha256(json.dumps(header,sort_keys=True,separators=(",",":"),allow_nan=False).encode())
        n=len(self.live)
        for array,dtype,shape in ((self.pts,np.int64,(5*n,)),(self.live,np.bool_,(n,)),
                                  (self.cut,np.bool_,(n,)),(self.motion,np.float32,(n,4)),
                                  (self.bodies,np.float32,(n,32,7)),(self.ball,np.float32,(5*n,8,3)),
                                  (rows,np.uint16,(n,4))):
            if not isinstance(array,np.ndarray) or array.dtype!=dtype or array.shape!=shape:
                raise ValueError("Invalid image panel dependencies")
            digest.update(f"{array.dtype.str}:{shape}".encode())
            digest.update(np.ascontiguousarray(array).view(np.uint8))
        expected["binding"]=digest.hexdigest()
        if not seal and info!=expected:
            raise ValueError("Stale or unversioned image panel bank")
        left,top,right,bottom=rows.astype(np.int32).T
        width,height=right-left,bottom-top
        visible=rows.any(1)
        valid=(self.live & (self.pts[2::5]!=np.iinfo(np.int64).min)
               & (left>0) & (top>0) & (right<960) & (bottom<540)
               & ((left>=480)|(right<480)) & ((top>=268)|(bottom<268))
               & (np.minimum(left,960-right)<=96) & (np.minimum(top,540-bottom)<=92)
               & (width>=144) & (width<=400) & (height>=92) & (height<=232)
               & (width*5>=6*height) & (width*4<=9*height))
        if np.any(rows%4) or np.any(visible & ~valid):
            raise ValueError("Invalid or unclocked image panel")
        if seal:
            self.meta["image_panels"]=expected

    def seal_image_panels(self):
        """Only for acquisition and half joins, after the last clock correction."""
        self._check_image_panels(seal=True)

    def _landing_binding(self):
        """Bind a reticle to the exact camera evidence used to check a flight."""
        n=len(self.live)
        header={k:self.meta.get(k) for k in ("match_id","clock","origin_pts","end_pts","timebase","layout")}
        header["reader"]="pitch-cross-v1"
        header["parts"]=[(p["source"],p["base"],p["scale"],p["tick"],p["count"],
                          p.get("first_cut"),p["meta"]["landing_marks"]["binding"])
                         for p in self.meta.get("segments",())]
        h=hashlib.sha256(json.dumps(header,sort_keys=True,separators=(",",":"),allow_nan=False).encode())
        for array,dtype,shape in ((self.pts,np.int64,(5*n,)),(self.live,np.bool_,(n,)),
                                  (self.cut,np.bool_,(n,)),(self.bodies,np.float32,(n,32,7)),
                                  (self.ball,np.float32,(5*n,8,3)),(self.landing_marks,np.float32,(n,3,3))):
            if not isinstance(array,np.ndarray) or array.dtype!=dtype or array.shape!=shape:
                raise ValueError("Invalid landing marker dependencies")
            h.update(f"{array.dtype.str}:{shape}".encode())
            h.update(np.ascontiguousarray(array).view(np.uint8))
        return h.hexdigest()

    def _check_landing(self, *, seal=False):
        a=self.landing_marks
        enabled=a is not None
        expected={"reader":"pitch-cross-v1"}
        info=self.meta.get("landing_marks")
        for p in self.meta.get("segments",()):
            part=p["meta"].get("landing_marks")
            if (("landing_marks" in p["meta"])!=enabled or
                    (enabled and (not isinstance(part,dict) or part.get("reader")!=expected["reader"]
                                  or not isinstance(part.get("binding"),str) or len(part["binding"])!=64))):
                raise ValueError("Different landing marker readers across recordings")
        if not enabled:
            if "landing_marks" in self.meta:
                raise ValueError("Missing versioned landing marker bank")
            return
        if seal and info!=expected:
            raise ValueError("Cannot reseal or change landing marker readers")
        expected["binding"]=self._landing_binding()
        if not seal and info!=expected:
            raise ValueError("Stale or unversioned landing marker bank")
        x,y,q=a.transpose(2,0,1)
        if (not np.isfinite(a).all() or np.any(a[q==0])
                or np.any(a[~self.live|(self.pts[2::5]==np.iinfo(np.int64).min)])
                or np.any((q!=0)&((x<0)|(x>=960)|(y<0)|(y>=540)|(q<=0)|(q>1)))):
            raise ValueError("Invalid or unclocked landing marker")
        if seal:
            self.meta["landing_marks"]=expected

    def seal_landing(self):
        """Only for the reader and half joiner, after the last clock correction."""
        self._check_landing(seal=True)

    def _mark_binding(self):
        """Detect swapped or stale numeric banks before any positional use."""
        n=len(self.live)
        header={k:self.meta.get(k) for k in ("match_id","clock","origin_pts","end_pts","timebase","layout")}
        header["aperture"]=self.meta["keeper_marks"]["aperture"]
        header["parts"]=[(p.get("source"),p.get("base"),p.get("scale"),p.get("tick"),
                          p.get("count"),p["meta"]["keeper_marks"].get("binding"))
                         for p in self.meta.get("segments",())]
        h=hashlib.sha256(json.dumps(header,sort_keys=True,separators=(",",":"),allow_nan=False).encode())
        for array,dtype,shape in ((self.pts,np.int64,(5*n,)),(self.live,np.bool_,(n,)),
                                  (self.cut,np.bool_,(n,)),(self.radar,np.uint8,(n,48,5)),
                                  (self.keeper_marks,np.uint8,(n,2,5))):
            if not isinstance(array,np.ndarray) or array.dtype!=dtype or array.shape!=shape:
                raise ValueError("Invalid goal-area measurement dependencies")
            h.update(np.ascontiguousarray(array).view(np.uint8))
        return h.hexdigest()

    def seal_keeper_marks(self):
        """Called only by the reader or half joiner after final clock corrections."""
        info=self.meta.get("keeper_marks",{})
        if info.get("aperture"):
            if "binding" in info:
                raise ValueError("Cannot reseal goal-area measurements")
            info["binding"]=self._mark_binding()
        self._check_keeper_marks()

    def _check_keeper_marks(self):
        a = self.keeper_marks
        meta = self.meta.get("keeper_marks", {})
        if not isinstance(meta,dict) or meta.get("aperture") not in (None,"ring-triangle-v1","ring-triangle-v2"):
            raise ValueError("Invalid goal-area image reader")
        version = meta.get("aperture")
        if version and a is None:
            raise ValueError("Missing versioned goal-area marker bank")
        for segment in self.meta.get("segments",()):
            other = segment["meta"].get("keeper_marks",{})
            if not isinstance(other,dict) or other.get("aperture")!=version:
                raise ValueError("Different goal-area image readers across recordings")
        if (version and meta.get("binding")!=self._mark_binding()) or ("binding" in meta and not version):
            raise ValueError("Stale goal-area measurements")
        if a is None:
            return
        n=len(self.live)
        if (a.shape!=(n,2,5) or a.dtype!=np.uint8 or self.pts.shape!=(5*n,)
                or self.live.shape!=(n,) or self.live.dtype!=np.bool_):
            raise ValueError("Invalid goal-area marker bank")
        x,y,shape,q,opposite=a.transpose(2,0,1)
        bad_x=(x<np.array([14,176]))|(x>np.array([46,208]))
        if version=="ring-triangle-v2":
            extra=bad_x|(shape==3)
            valid=((shape==1)|(shape==3))&(q>=225)&(opposite<20)
            outside=(x<np.array([14,170]))|(x>np.array([52,208]))
            bad_x=outside|(extra&~valid)|(shape==2)
        if (np.any(a[q==0]) or np.any(a[~self.live|(self.pts[2::5]==np.iinfo(np.int64).min)])
                or np.any((q>0)&(bad_x|(y<46)|(y>82)|(shape<1)|(shape>4)|(q<190)|(opposite>36)))):
            raise ValueError("Invalid or unclocked goal-area marker")

    def _check_feet(self):
        a = self.contact_feet
        if a is None:
            return
        n = len(self.live)
        if (a.shape!=(5*n,8,4) or a.dtype!=np.float32 or not np.isfinite(a).all()
                or self.pts.shape!=(5*n,) or self.live.shape!=(n,) or self.live.dtype!=np.bool_):
            raise ValueError("Invalid contact measurement bank")
        # A paired local input has two independent sampling origins. Its
        # second half may start on an odd index of the combined PTS vector.
        index = np.arange(5*n)
        segments = self.meta.get("segments")
        if segments is not None:
            end = 0
            for part in segments:
                if (type(part.get("tick")) is not int or type(part.get("count")) is not int
                        or part["tick"]!=end or not 0<part["count"]<=n-end):
                    raise ValueError("Invalid contact segment clock")
                start = end
                end += part["count"]
                index[start*5:end*5] -= 5*start
            if end!=n:
                raise ValueError("Incomplete contact segment clock")
        ok = (self.live.repeat(5) & (self.pts!=np.iinfo(np.int64).min)
              & (index%2==0) & (index%5!=2))
        x,y,h,q = a.transpose(2,0,1)
        if (np.any(a[~ok]) or np.any(a[q==0])
                or np.any((q!=0)&((x<=5)|(x>=955)|(y<=55)|(y>=502)
                                  |(h<=15)|(h>=90)|(q<.28)|(q>1)))):
            raise ValueError("Invalid or unclocked contact measurements")

    def _check_glyphs(self):
        a = self.glyphs
        if a is None:
            return
        n = len(self.live)
        if (a.shape!=(n,16,4) or a.dtype!=np.uint8 or self.pts.shape!=(5*n,)
                or self.live.shape!=(n,) or self.live.dtype!=np.bool_):
            raise ValueError("Invalid auxiliary marker bank")
        x,y,side,q = a.transpose(2,0,1)
        if (np.any(a[q==0]) or np.any(a[~self.live | (self.pts[2::5]==np.iinfo(np.int64).min)])
                or np.any((q>0)&((x<9)|(x>214)|(y<4)|(y>123)|(side>1)|(q<132)|(q>165)))):
            raise ValueError("Invalid or unclocked player marker")

    def _check_cross(self):
        a = self.cross_ball
        if a is None:
            return
        n = len(self.live)
        if (a.shape != (5*n,6,6) or a.dtype != np.uint8 or self.pts.shape != (5*n,)
                or self.live.shape != (n,) or self.live.dtype != np.bool_):
            raise ValueError("Invalid 30 Hz HUD measurement bank")
        x,y,q = a[:,:,:3].transpose(2,0,1)
        if (np.any((q>0) & ((x<9)|(x>214)|(y<4)|(y>123))) or np.any(a[q==0])
                or np.any(a[~self.live.repeat(5) | (self.pts==np.iinfo(np.int64).min)])):
            raise ValueError("Invalid or unclocked HUD cross")

    @classmethod
    def empty(cls, mid, n, timebase, **meta):
        if not (0 < n <= 100_000):
            raise ValueError("Invalid recording size")
        return cls(dict(meta, match_id=int(mid), timebase=list(timebase)),
                   np.full(n*5,np.iinfo(np.int64).min,np.int64),np.zeros(n,bool),np.zeros(n,bool),
                   np.zeros((n,32,7),np.float32),np.zeros((n,48,5),np.uint8),
                   np.zeros((n*5,8,3),np.float32),np.zeros((n,24,4),np.int16),[])

    def save(self, path):
        # Developer replay cache only. Never load pickled objects.
        status_rows(self.meta.get("status",[]),len(self.live))
        self._check_cross()
        self._check_glyphs()
        self._check_feet()
        self._check_keeper_marks()
        self._check_landing()
        self._check_image_panels()
        self._check_shadows()
        with Path(path).open("xb") as f:
            np.savez_compressed(f,meta=json.dumps(self.meta,separators=(",",":")),pts=self.pts,
                                live=self.live,cut=self.cut,bodies=self.bodies,radar=self.radar,
                                ball=self.ball,lines=self.lines,reads=json.dumps(self.reads),
                                **{k:a for k,a in (("markers",self.markers),("motion",self.motion),
                                                   ("edge_ball",self.edge_ball),("cross_ball",self.cross_ball),
                                                   ("glyphs",self.glyphs),("contact_feet",self.contact_feet),
                                                   ("keeper_marks",self.keeper_marks),
                                                   ("landing_marks",self.landing_marks),
                                                   ("image_panels",self.image_panels),
                                                   ("ball_shadows",self.ball_shadows))
                                   if a is not None})

    @classmethod
    def load(cls, path):
        with np.load(path,allow_pickle=False) as d:
            result = cls(json.loads(str(d["meta"])),d["pts"],d["live"],d["cut"],d["bodies"],
                         d["radar"],d["ball"],d["lines"],json.loads(str(d["reads"])),
                         d["markers"] if "markers" in d else None,
                         d["motion"] if "motion" in d else None,
                         d["edge_ball"] if "edge_ball" in d else None,
                         d["cross_ball"] if "cross_ball" in d else None,
                         d["glyphs"] if "glyphs" in d else None,
                         d["contact_feet"] if "contact_feet" in d else None,
                         d["keeper_marks"] if "keeper_marks" in d else None,
                         d["landing_marks"] if "landing_marks" in d else None,
                         d["image_panels"] if "image_panels" in d else None,
                         d["ball_shadows"] if "ball_shadows" in d else None)
        n = len(result.live)
        status_rows(result.meta.get("status",[]),n)
        if not (n == len(result.radar) == len(result.bodies) == len(result.cut) == len(result.lines)
                and len(result.pts) == len(result.ball) == 5*n
                and (result.markers is None or result.markers.shape==(n,32,7))
                and (result.motion is None or (result.motion.shape==(n,4) and
                     result.motion.dtype == np.float32 and np.isfinite(result.motion).all()
                     and (result.motion[:,2:]>=0).all()))):
            raise ValueError("Invalid measurement clock")
        if result.edge_ball is not None:
            a=result.edge_ball
            if (a.shape!=(n,6,3) or a.dtype!=np.float32 or not np.isfinite(a).all() or
                    (a<0).any() or (a>np.array([214,123,1])).any()):
                raise ValueError("Invalid restart measurements")
            x,y,q=a.transpose(2,0,1)
            if np.any((q>0)&((x<9)|(y<4)|((x>=13)&(x<=210)&(y>=11)&(y<=116)))):
                raise ValueError("Restart peaks must be outside the regular HUD crop")
        result._check_cross()
        result._check_glyphs()
        result._check_feet()
        result._check_keeper_marks()
        result._check_landing()
        result._check_image_panels()
        result._check_shadows()
        return result


def legacy(directory, track, pulse=lambda: None):
    """Replay original sensor files. No interpolation of the supporting raw data."""
    from siege_ai_v2.scouting_contacts import measurement_folder
    from siege_engine.tracking.timeline import CUT
    import hashlib
    folder = measurement_folder(Path(directory))
    spec = json.loads((folder/"source.json").read_bytes())
    n = len(track.flags)
    if (str(spec["vod"]) != track.meta["vod"] or round(1e6*spec["start"]) != track.meta["start_us"]
            or spec["hz"] != 30 or not (5*n-30 < spec["count"] <= 5*n)):
        raise ValueError("Unbound measurement header")
    timeline = Path(directory)/"timeline.json"
    provenance = json.loads(timeline.read_bytes()).get("scouting_provenance") or {}
    hashes = provenance.get("camera_blocks",{})
    out = Observations.empty(track.meta["match_id"],n,(1,30),clock="legacy_grid",
                             origin_pts=0,start_us=track.meta["start_us"],vod=track.meta["vod"])
    out.live[:] = track.live
    out.cut[:] = (track.flags & CUT) > 0
    for start in range(0,spec["count"],1800):
        pulse()
        target = folder/f"{start:06d}.json.gz"
        raw = target.read_bytes()
        if target.name in hashes and hashlib.sha256(raw).hexdigest() != hashes[target.name]:
            raise ValueError("Measurement hash mismatch")
        rows = json.loads(gzip.decompress(raw))
        if len(rows) != min(1800,spec["count"] - start):
            raise ValueError("Partial measurement block")
        for off, row in enumerate(rows):
            i = start + off
            out.pts[i] = i
            if row[1]:
                k = min(len(row[1]),8)
                out.ball[i,:k] = row[1][:k]
            if i % 5 != 2:
                continue
            j = i//5
            if row[2]:
                k = min(48,len(row[2]))
                out.radar[j,:k] = row[2][:k]
            players = row[3] if row[3] is not None else rows[off-1][3]
            if players:
                k = min(len(players),32)
                out.bodies[j,:k] = [p[:7] for p in players[:k]]
            if row[4]:
                k = min(24,len(row[4]))
                out.lines[j,:k] = row[4][:k]
    appearance = provenance.get("appearance")
    if appearance and appearance["decision"].get("selected"):
        from siege_ai_v2.scouting_ball_scan import read_block, BLOCK
        from siege_ai_v2.recovery_signals import digest
        folder = Path(directory).parents[2]/"scouting-signals"
        chosen = None
        for manifest in folder.glob("*/appearance/*/manifest.json"):
            info = json.loads(manifest.read_bytes())
            if digest(info) == appearance["checksum"] and digest(info["spec"]) == manifest.parent.name:
                chosen = manifest.parent, info
                break
        if chosen is None:
            raise ValueError("Selected appearance measurements unavailable")
        path, info = chosen
        source = info["spec"]["source"]
        if (source["fixture"] != track.meta["match_id"] or str(source["vod"]) != track.meta["vod"]
                or source["count"] != n or round(source["start"]*1e6) != track.meta["start_us"]):
            raise ValueError("Appearance scan belongs to a different match")
        out.ball[:] = 0
        for lo in range(0,n*5,BLOCK):
            rows = read_block(path/f"{lo:06d}.json.gz",[path.name,lo,min(lo+BLOCK,n*5)],
                              info["blocks"][str(lo)])
            for i,row in enumerate(rows,lo):
                if row:
                    out.ball[i,:len(row)] = row
        out.meta["model"] = "dark"
    return out
