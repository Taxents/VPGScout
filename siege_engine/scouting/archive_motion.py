"""Source-clock contact evidence for checksum-bound v2 reconstructions.

The archived camera reader sampled the ball at 30 Hz and player bodies at
15 Hz. Those are nominal legacy timestamps. An interpolated playback guide
or a repeated body cannot serve as a new measured contact. No video, OCR
text, roster labels or predictions are written by this reader.
"""
from __future__ import annotations

import gzip
from dataclasses import dataclass
import io
import json
from hashlib import sha256
from pathlib import Path
import re
import zlib

import numpy as np

from ..tracking.ball import ground
from ..tracking.timeline import CAMERA_OK
from .contact import Trace


def _check(condition):
    if not condition:
        raise ValueError("Unbound archived camera input")


@dataclass(frozen=True)
class ArchivePeaks:
    """Unassigned camera and radar measurements. No playback interpolation."""
    match_id: int
    revision: str
    timestamps: np.ndarray
    ball: np.ndarray
    radar: np.ndarray
    bodies: np.ndarray
    clock: str = "legacy_grid"

    @classmethod
    def empty(cls, mid, rev, time):
        size=len(time)
        return cls(mid,rev,time,np.zeros((size,8,3),np.float32),
                   np.zeros((size,48,5),np.uint8),np.zeros(((size+1)//2,32,7),np.float32))

    def freeze(self):
        for array in (self.ball,self.radar,self.bodies,self.timestamps):
            array.flags.writeable=False


def _copy_peaks(bank, rows, begin):
    """Validate before narrowing. Keep the exact original ordering and scale."""
    _check(begin%2==0 and not any(r[3] for r in rows[1::2]))
    for column,output,limit,step in (
            (1,bank.ball,(960,540,1),1), (2,bank.radar,(223,127,255,255,255),1),
            (3,bank.bodies,(960,540,540,1,255,255,255),2)):
        count=output.shape[1]
        loc=[]
        values=[]
        for i,r in enumerate(rows[::step],begin//step):
            peaks=r[column] or ()
            if not peaks:
                continue
            loc.extend([i]*min(count,len(peaks)))
            values.extend(peaks[:count])
        if not values:
            continue
        data=np.asarray(values)
        _check(data.shape==(len(values),len(limit)) and data.dtype.kind in "iuf"
               and (data>=0).all() and (data<=limit).all())
        if column==2:
            _check(data.dtype.kind in "iu")
        ix=np.arange(len(loc))
        order=ix-np.maximum.accumulate(np.where(np.diff(loc,prepend=-1)!=0,ix,0))
        output[loc,order]=data


def _block(path,expected,count):
    _check(path.stat().st_size<=12<<20)
    raw=path.read_bytes()
    _check(sha256(raw).hexdigest()==expected)
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        text=stream.read((24<<20)+1)
    _check(len(text)<=24<<20)
    rows=json.loads(text)
    _check(len(rows)==count)
    return rows


def _source(root,revision,track,data):
    mid=track.meta["match_id"]
    _check(type(mid) is int and mid>0 and re.fullmatch("[a-f0-9]{64}",revision)
           and track.meta.get("clock")=="legacy_grid" and track.meta["timebase"]==[1,6]
           and track.meta["vod"]==str(data["vod"]) and data["id"]==mid and data["fps"]==6
           and data["revision"]==revision and data["persistent_slots"]
           and track.meta.get("start_us")==round(1e6*data["start"])
           and np.array_equal(track.pts,np.arange(len(data["frames"]))))
    root=Path(root)
    base=root/"scouting-reconstructions"/str(mid)
    path=base/revision/"timeline.json"
    if not path.is_file():
        intake=root/"scouting-intake"
        paths=[p for p in intake.glob(f"*/{revision}/timeline.json")
               if re.fullmatch("[a-f0-9]{64}",p.parent.parent.name)]
        if paths:
            _check(len(paths)==1)
            path=paths[0]
            base=path.parent.parent
    if not path.is_file():
        raise FileNotFoundError("Camera data unavailable")
    _check(path.resolve().is_relative_to(root.resolve()) and path.stat().st_size<=96<<20)
    blob=path.read_bytes()
    _check(sha256(blob).hexdigest()==revision)
    original=json.loads(blob)
    n=len(track.pts)
    _check(original["persistent_slots"] and original["fps"]==6 and original["id"]==mid
           and str(original["vod"])==track.meta["vod"] and original["start"]==data["start"]
           and original["projection_model"]==data["projection_model"] and len(original["frames"])==n)
    stamps=original["scouting_provenance"]["camera_blocks"]
    folder=base/"measurements"
    info=json.loads((folder/"source.json").read_bytes())
    count=n//6*30
    _check(info==dict(vod=track.meta["vod"],start=data["start"],hz=30,count=count,version=1)
           and count>0 and set(stamps)=={f"{a:06d}.json.gz" for a in range(0,count,1800)})
    # A primary scan is independent corroboration. When a different
    # appearance was selected, never silently fall back to the primary.
    alternate=original["scouting_provenance"].get("appearance")
    peaks=None
    if alternate and alternate["decision"].get("selected"):
        from siege_ai_v2.scouting_ball_scan import location,read_block,BLOCK,digest
        proof=alternate["checksum"]
        for path in sorted((location(root/"vpg_intelligence.sqlite",original)/"appearance").glob("*/manifest.json")):
            manifest=json.loads(path.read_bytes())
            if digest(manifest)!=proof:
                continue
            spec=manifest["spec"]
            _check(digest(spec)==path.parent.name and spec["source"]==dict(
                fixture=mid,vod=track.meta["vod"],start=data["start"],fps=6,count=n))
            peaks=[]
            for a in range(0,count,BLOCK):
                peaks.extend(read_block(path.parent/f"{a:06d}.json.gz",
                      [path.parent.name,a,min(count,a+BLOCK)],manifest["blocks"][str(a)]))
            _check(len(peaks)==count)
            break
        _check(peaks is not None)
    return folder,stamps,count,peaks


def read(root,revision,track,data,*,peaks=False):
    """Match camera rays using the exact legacy foot and ball projection rules."""
    from siege_ai_v2.scouting_contacts import inspect
    folder,stamps,count,alternate=_source(root,revision,track,data)
    frames=data["frames"]
    model=data["projection_model"]
    n=len(track.pts)
    time=(np.arange(5*n,dtype=np.float64)-2)/30.
    time[count:]=np.nan
    bank=ArchivePeaks.empty(track.meta["match_id"],revision,time) if peaks else None
    owners=np.full(5*n,-1,np.int16)
    pixels=np.full((5*n,2),np.nan,np.float32)
    active=~track.contact_blocked&track.direct[:,22]&((track.flags&CAMERA_OK)!=0)
    # A pose and a direct ball location are required at both ends of a
    # substep. Interpolation only selects the neighbourhood of the raw peak.
    boundaries=track.boundaries
    for a in range(0,count,1800):
        name=f"{a:06d}.json.gz"
        rows=_block(folder/name,stamps[name],min(count-a,1800))
        if alternate is not None:
            for i,row in enumerate(rows,a):
                row[1]=alternate[i]
        if bank is not None:
            _copy_peaks(bank,rows,a)
        for i,row in enumerate(rows,a):
            t,phase=divmod(i-2,5)
            u=t+int(phase>0)
            if t<0 or u>=n or not active[t] or not active[u] or (u!=t and boundaries[u]):
                continue
            observation=inspect(frames,model,i,row)
            if observation is not None:
                point,slot=observation
                pixels[i]=point
                if slot is not None:
                    _check(i%2==0 and 0<=slot<22)
                    owners[i]=slot
    coords=np.full_like(pixels,np.nan)
    at=np.flatnonzero(np.isfinite(pixels).all(1))
    t,phase=np.divmod(at-2,5)
    u=t+(phase>0)
    r=phase[:,None].astype(np.float32)/5
    blend=lambda a:a[t]+(a[u]-a[t])*r
    world=ground(pixels[at],blend(track.camera))
    accepted=np.linalg.norm(world-blend(track.xy[:,22]),axis=1)<=1.45
    coords[at[accepted]]=world[accepted]
    owners[at[~accepted]]=-1
    proof=dict(status="verified",clock="legacy_grid",source=revision,blocks=len(stamps),
               ball=int(accepted.sum()),contact=int((owners>=0).sum()),feet_hz=15,ball_hz=30,
               appearance="alternate" if alternate is not None else "primary")
    if bank is not None:
        bank.freeze()
        proof["raw_exposures"]=count
    return Trace(owners,coords,time,cadence=2,peaks=bank),proof


def optional(root,revision,track,data,*,peaks=False):
    """A missing or invalid sidecar cannot promote or supply any evidence."""
    try:
        return read(root,revision,track,data,peaks=peaks)
    except FileNotFoundError:
        return None,dict(status="sensor_files_unavailable")
    except (OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError,IndexError,
            EOFError,RecursionError,zlib.error):
        return None,dict(status="sensor_binding_refused")
