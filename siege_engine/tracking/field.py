"""Verified camera calibration, sensor fusion and anonymous min-cost flow.

Build with python -m siege_engine.tracking.field --build. A source change
requires a new versioned binary. Older libraries remain usable by the process
which opened them. There is no library lookup relative to an imported video.
"""
from __future__ import annotations

import ctypes
import functools
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
APP = ROOT/"siege-studio"
CRATE = ROOT/"siege_engine"/"field_native"
BINARY = "siege_field.dll" if os.name=="nt" else "libsiege_field.so"
CACHE = APP/"runtime"/"field"


def source_id():
    h = sha256()
    for path in [CRATE/"Cargo.toml",CRATE/"Cargo.lock",*sorted((CRATE/"src").rglob("*.rs"))]:
        h.update(path.relative_to(CRATE).as_posix().encode()+b"\0"+path.read_bytes())
    return h.hexdigest()


def build():
    source = source_id()
    tool = [str(APP/"build_msvc.cmd")] if os.name=="nt" else ["cargo"]
    shared = ["--manifest-path","../siege_engine/field_native/Cargo.toml",
              "--locked","--offline","--target-dir","target/field"]
    for task in (["test"],["build","--release"]):
        subprocess.run(tool+task+shared,cwd=APP,check=True)
    artifact = APP/"target/field/release"/BINARY
    if not artifact.is_file() or source_id()!=source:
        raise RuntimeError("Compiled field solver is unavailable or changed")
    binary = sha256(artifact.read_bytes()).hexdigest()
    dest = CACHE/source
    CACHE.mkdir(parents=True,exist_ok=True)
    if not dest.exists():
        with tempfile.TemporaryDirectory(dir=CACHE) as box:
            temp = Path(box)/source
            temp.mkdir()
            shutil.copyfile(artifact,temp/BINARY)
            (temp/"receipt.json").write_text(json.dumps(dict(source=source,binary=binary)),encoding="utf-8")
            os.replace(temp,dest)
    native.cache_clear()
    if native() is None:
        raise RuntimeError("Native solver failed to load")
    return dest/BINARY


def identity():
    try:
        version = source_id()
    except FileNotFoundError:
        return None
    folder = CACHE/version
    file = folder/BINARY
    receipt = folder/"receipt.json"
    if not file.exists() and not receipt.exists():
        return None
    if file.absolute()!=file.resolve() or receipt.absolute()!=receipt.resolve():
        raise ValueError("Field solver may not be redirected")
    data = json.loads(receipt.read_bytes())
    if data!={"source":version,"binary":sha256(file.read_bytes()).hexdigest()}:
        raise ValueError("Field solver does not match its release")
    return file,data


@functools.lru_cache(maxsize=1)
def native():
    verified = identity()
    if verified is None:
        return None
    file,_ = verified
    lib = ctypes.CDLL(str(file))
    run = lib.siege_assign_v1
    run.restype = ctypes.c_int
    run.argtypes = [ctypes.c_void_p,ctypes.c_size_t,ctypes.c_size_t,
                    ctypes.c_int,ctypes.c_void_p]
    for symbol in ("siege_camera_v1","siege_fuse_v1"):
        operation = getattr(lib,symbol,None)
        if operation is not None:
            operation.argtypes = [ctypes.c_void_p]*5 + [ctypes.c_size_t] + [ctypes.c_void_p]*2
            operation.restype = ctypes.c_int
        setattr(run,symbol,operation)
    return run


def _checked(arrays):
    """Keep contiguous, correctly aligned buffers alive throughout the C call."""
    for data,shape,dtype in arrays:
        if data.shape != shape or data.dtype != dtype:
            raise ValueError("Unexpected field observation layout")
        yield np.require(data, requirements=("C","A"))


def camera(obs, model, live, boundaries):
    """Return the raw registered poses, before common temporal validation."""
    run = getattr(native(),"siege_camera_v1",None)
    if run is None:
        return None
    n = len(live)
    if not (0 < n <= 100_000):
        raise ValueError("Invalid detector batch size")
    state = live.astype(np.uint8) + 2*boundaries.astype(np.uint8)
    arrays = list(_checked(((obs.bodies,(n,32,7),np.float32),
                            (obs.radar,(n,48,5),np.uint8),
                            (obs.lines,(n,24,4),np.int16),
                            (model,(n,3),np.float64),
                            (state,(n,),np.uint8))))
    poses = np.empty((n,6),np.float32)
    hits = np.empty(n,np.int16)
    status = run(*(a.ctypes.data for a in arrays), n, poses.ctypes.data, hits.ctypes.data)
    if status:
        raise ValueError(f"Unable to register camera ({status})")
    return poses,hits


def fuse(live, uv, confidence, hud, keepers, good, shirts, kits, pointers, strong):
    """Preserve both candidate order and floating point quality for the graph."""
    run = getattr(native(),"siege_fuse_v1",None)
    if run is None:
        return None
    n = len(live)
    if not (0 < n <= 100_000):
        raise ValueError("Invalid camera-fusion batch size")
    # In a conflict only an independently strong shirt can override a glyph.
    # An unassigned peak alone cannot establish a second player in a duel.
    labels = np.stack((good,shirts,kits,pointers,strong,strong,np.zeros_like(strong)),
                      axis=-1).astype(np.int8,copy=False)
    arrays = list(_checked(((uv,(n,32,2),np.float32),
                            (confidence,(n,32),np.float32),
                            (labels,(n,32,7),np.int8),
                            (hud,(n,48,5),np.uint8),
                            (keepers,(n,48),np.bool_))))
    output = np.zeros((n,80,5),np.float64)
    lengths = np.zeros((n,2),np.uint8)
    status = run(*(a.ctypes.data for a in arrays), n, output.ctypes.data, lengths.ctypes.data)
    if status:
        raise ValueError(f"Unable to fuse observations ({status})")
    return ((output[i,:a],output[i,a:a+b]) if live[i] else None
            for i,(a,b) in enumerate(lengths))


def select(rows, side):
    """Solve one side independently, without writing the shared timeline."""
    n = len(rows)
    width = max((len(pair[side]) for pair in rows),default=0)
    if not width:
        return
    if width>96 or n>12000:
        raise ValueError("Invalid active play dimensions")
    data = np.zeros((n,width,5),np.float32)
    for i,pair in enumerate(rows):
        p = pair[side]
        if len(p):
            data[i,:len(p)] = p
    selected = np.full((n,11),-1,np.int32)
    status = native()(data.ctypes.data,n,width,side,selected.ctypes.data)
    if status:
        raise ValueError(f"Unable to assign shot ({status})")
    return chosen_rows(data, selected)


def chosen_rows(data, selected):
    """Withhold ownership when a free candidate continues the measured path better."""
    t,j = np.nonzero(selected>=0)
    encoded = selected[t,j]
    if not len(t):
        return t,j,encoded,np.empty((0,5),np.float32)
    pos = data[t,encoded&255]
    unclaimed = data[:,:,2]>=.69
    unclaimed[t,encoded&255] = False
    frames, peaks = np.nonzero(unclaimed)
    if not len(frames):
        return t,j,encoded,pos
    contested = np.zeros_like(selected,dtype=bool)
    # An unselected candidate may continue a different person's track
    # appreciably better than a long lateral move. Check both directions.
    # Bound memory on many simultaneous high-scoring reserve detections.
    for start in range(0,len(frames),4096):
        times = frames[start:start+4096]
        index = peaks[start:start+4096]
        for sign in (-1,1):
            inside=(times+sign>=0)&(times+sign<len(data))
            at=times[inside]
            point=index[inside]
            if len(at)==0:
                continue
            a,b=selected[at],selected[at+sign]
            ok=(a>=0)&(b>=0)
            row,slot=np.nonzero(ok)
            frame=at[row]
            before=data[frame,a[row,slot]&255]
            after=data[frame+sign,b[row,slot]&255]
            alt=data[frame,point[row]]
            step=np.sum((before[:,:2]-after[:,:2])**2,axis=1)
            close=np.sum((before[:,:2]-alt[:,:2])**2,axis=1)
            residual=np.sum((after[:,:2]-alt[:,:2])**2,axis=1)
            prefer=((step>1.2**2)&(close<3.7**2)&(residual<1.6**2)&
                    ((np.sqrt(residual)+.55)<np.sqrt(step)))
            contested[frame[prefer],slot[prefer]]=True
    encoded[contested[t,j]] |= 256
    return t,j,encoded,pos


def emit(track, start, side, chosen):
    """Apply a selection on the calling thread, including shared dispute bits."""
    if chosen is None:
        return
    t,slot,encoded,pos = chosen
    ids = slot+side*11
    at = t+start
    track.xy[at,ids] = pos[:,:2]
    track.source[at,ids] = pos[:,3].astype(np.uint8)
    track.sigma[at,ids] = np.clip(np.rint(16*(1.-pos[:,2])),3,254).astype(np.uint8)
    exterior = pos[:,4]==4
    track.sigma[at[exterior],ids[exterior]] = np.maximum(12,track.sigma[at[exterior],ids[exterior]])
    ambiguous = ((encoded&768)!=0) | (pos[:,4]>=3) | (pos[:,4]==1-side)
    np.bitwise_or.at(track.disputes,at[ambiguous],(1<<ids[ambiguous]).astype(np.uint32))


def assign(track, start, rows, side):
    """Emit one capacity-constrained path per play and anonymous position."""
    emit(track, start, side, select(rows, side))


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build",action="store_true")
    args = parser.parse_args()
    print(build() if args.build else identity())
