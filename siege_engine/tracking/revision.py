"""Bind reprocessing to the exact media, clock, algorithm and sensor history."""
from __future__ import annotations

import base64
import functools
from hashlib import blake2b, sha256
from pathlib import Path

import numpy as np

from .solver import solve, preserve_prefix
from .timeline import Timeline


@functools.lru_cache(maxsize=1)
def algorithm():
    from .field import identity
    h=sha256()
    binary = identity()
    h.update(binary[1]["binary"].encode() if binary else b"local")
    folder=Path(__file__).parent
    # Include new calibration files and solver helpers by default. A partial
    # allowlist can silently reuse an obsolete solution after a model update.
    for file in sorted([*folder.glob("*.py"), *(folder/"models").glob("*.json")]):
        if file.name == "train_association.py":
            continue
        h.update(file.relative_to(folder).as_posix().encode() + b"\0")
        h.update(sha256(file.read_bytes()).digest())
    return h.hexdigest()


def fingerprints(obs):
    """One digest per decision tick. Include all five 30 Hz exposures."""
    n=len(obs.live)
    arrays=(obs.pts.reshape(n,5),obs.live[:,None],obs.cut[:,None],obs.bodies,
            obs.radar,obs.ball.reshape(n,5,8,3),obs.lines)
    if obs.markers is not None:
        arrays=(*arrays,obs.markers)
    if obs.motion is not None:
        arrays=(*arrays,obs.motion)
    if obs.edge_ball is not None:
        arrays=(*arrays,obs.edge_ball)
    if obs.cross_ball is not None:
        arrays=(*arrays,obs.cross_ball.reshape(n,5,6,6))
    if obs.glyphs is not None:
        arrays=(*arrays,obs.glyphs)
    if obs.contact_feet is not None:
        arrays=(*arrays,obs.contact_feet.reshape(n,5,8,4))
    if obs.keeper_marks is not None:
        arrays=(*arrays,obs.keeper_marks)
        version=obs.meta.get("keeper_marks",{}).get("aperture")
        if version is not None:
            # Identical symbol coordinates from the old colour-only reader
            # do not provide the same evidence as verified shape samples.
            tag=np.frombuffer(sha256(version.encode("ascii")).digest()[:12],np.uint8)
            arrays=(*arrays,np.broadcast_to(tag,(n,len(tag))))
    obs._check_landing()
    if obs.landing_marks is not None:
        version=obs.meta["landing_marks"]["reader"]
        tag=np.frombuffer(sha256(version.encode("ascii")).digest()[:12],np.uint8)
        arrays=(*arrays,obs.landing_marks,np.broadcast_to(tag,(n,len(tag))))
    obs._check_image_panels()
    if obs.image_panels is not None:
        version=obs.meta["image_panels"]["reader"]
        tag=np.frombuffer(sha256(version.encode("ascii")).digest()[:12],np.uint8)
        arrays=(*arrays,obs.image_panels,np.broadcast_to(tag,(n,len(tag))))
    obs._check_shadows()
    if obs.ball_shadows is not None:
        version=obs.meta["ball_shadows"]["reader"]
        tag=np.frombuffer(sha256(version.encode("ascii")).digest()[:12],np.uint8)
        arrays=(*arrays,obs.ball_shadows,np.broadcast_to(tag,(n,len(tag))))
    rows=[np.ascontiguousarray(a).view(np.uint8).reshape(n,-1) for a in arrays]
    packed=np.concatenate(rows,axis=1)
    return b"".join(blake2b(row,digest_size=12).digest() for row in packed)


def changed_window(previous, obs, current, media):
    meta=previous.meta
    if (meta["match_id"]!=obs.meta["match_id"] or meta["timebase"]!=obs.meta["timebase"]
            or meta.get("clock")!=obs.meta["clock"] or meta.get("origin_pts")!=obs.meta["origin_pts"]
            or meta.get("start_us",0)!=obs.meta.get("start_us",0)
            or meta.get("hud_layout")!=obs.meta.get("layout")
            or meta.get("vod","")!=obs.meta.get("vod","") or meta.get("media")!=media
            or meta.get("solver")!=algorithm() or len(previous.pts)!=len(obs.live)):
        return 0,len(obs.live)
    before=base64.b64decode(meta["input_ticks"],validate=True)
    if len(before)!=len(current) or len(before)!=12*len(obs.live):
        raise ValueError("Invalid input history")
    a=np.frombuffer(before,dtype="V12")
    b=np.frombuffer(current,dtype="V12")
    changes=np.flatnonzero(a!=b)
    return (int(changes[0]),int(changes[-1])+1) if len(changes) else (len(a),len(a))


def _splice_diagnostics(track, previous, first, last):
    """Keep provenance on the same side of each seam as the stored samples."""
    from .smoother import runs
    from .timeline import CAMERA_OK, CUT
    from .pitch import splice_metric
    splice_metric(track, previous, first, last)
    n = len(track.flags)
    hud = np.zeros(n, bool)
    pivots = []
    for data, lo, hi in ((previous.meta,0,first), (track.meta,first,last),
                         (previous.meta,last,n)):
        for a,b in data.get("misregistered_hud", ()):
            if a < hi and lo < b:
                hud[max(a,lo):min(b,hi)] = True
        # A reset is centred on a cut. Retain the associated blend window
        # from its own solve even when it extends across the revision seam.
        for a,pivot,b in data.get("formation_resets", ()):
            if lo <= pivot < hi and track.flags[pivot] & CUT:
                pivots.append([a,pivot,b])
    for key, values in (("misregistered_hud", [[int(a),int(b)] for a,b in runs(hud)]),
                        ("formation_resets", pivots)):
        if values:
            track.meta[key] = values
        else:
            track.meta.pop(key, None)
    track.meta["pose_ticks"] = int(np.count_nonzero(track.flags & CAMERA_OK))
    # These are solver totals. The retained timelines do not store a
    # per-frame breakdown from which to compute a truthful merged value.
    for key in ("field_pose_anchors", "optical_constraints"):
        track.meta.pop(key, None)


def splice(track,previous,first,last):
    """Align the altered observations to the stable slot order on both sides.

    Cutting out a few observations can change the ordering at the start of
    a shot. The unchanged tails on either side give a much stronger anchor
    than kit colour alone. Match each team separately and never extrapolate
    an identity through an uncertain exchange.
    """
    from scipy.optimize import linear_sum_assignment
    from .smoother import runs
    from .timeline import AIR, REFERENCE

    n=len(track.pts)
    if not 0<=first<last<=n or not np.array_equal(track.pts[last:],previous.pts[last:]):
        raise ValueError("Invalid source revision window")
    from . import corner_audit, corner_sites
    current_corners=corner_sites.holds(track)
    current_conflicts=corner_audit.rows(track)
    boundaries=track.boundaries | previous.boundaries
    starts=np.flatnonzero(boundaries)
    # A disputed display-only addition must never change slot correspondence.
    new=track.identity_supported
    old=previous.identity_supported
    mapping=np.tile(np.arange(23,dtype=np.int16),(n,1))
    for a,b in zip(starts,np.r_[starts[1:],n],strict=True):
        lo,hi=max(a,first),min(b,last)
        if lo>=hi or not track.live[a]:
            continue
        left=np.arange(max(a,lo-24),lo)
        right=np.arange(hi,min(b,hi+24))
        if not len(left) and not len(right):
            continue
        context=np.r_[left,right]
        for offset in (0,11):
            indices=np.arange(offset,offset+11)
            before=previous.xy[context,offset:offset+11]
            after=track.xy[context,offset:offset+11]
            seen=old[context,offset:offset+11,None] & new[context,None,offset:offset+11]
            distances=np.linalg.norm(before[:,:,None,:]-after[:,None,:,:],axis=-1)
            count=seen.sum(0)
            penalized=np.where(seen,np.minimum(distances,10),4.).mean(0)
            cost=penalized + (1.-np.eye(11))*.08
            rows,cols=linear_sum_assignment(cost)
            if np.array_equal(rows,cols):
                continue
            # If a changed slot has no secure match, keep both sides of
            # that exchange anonymous until a new explicit name cue.
            for i,j in zip(rows,cols,strict=True):
                if i!=j:
                    mapping[lo:hi,offset+i]=offset+j
                    if count[i,j]<3 or cost[i,j]>2.0:
                        track.disputes[lo:hi] |= np.uint32((1<<(offset+int(i)))|(1<<(offset+int(j))))
    bits=np.arange(23,dtype=np.uint32)
    movers=np.flatnonzero((mapping!=bits).any(1))
    if len(movers):
        perm=mapping[movers]
        for field in ("xy","source","sigma"):
            v=getattr(track,field)
            v[movers]=v[movers[:,None],perm]
        disc=track.disputes[movers,None]
        track.disputes[movers]=np.bitwise_or.reduce(
            ((disc >> perm.astype(np.uint32)) & 1) << bits, axis=1)
    inverse=np.argsort(mapping,axis=1)
    edits=[]
    for j,a,b,l,r,kind in track.repairs:
        begin,end=max(a,first),min(b,last)
        if begin>=end:
            continue
        slots=inverse[begin:end,j]
        for slot in np.unique(slots):
            for i,k in runs(slots==slot):
                edits.append([int(slot),int(begin+i),int(begin+k),l,r,kind])
    track.repairs=edits
    # The prefix helper now sees only the clipped repair records. Restore
    # the complete setup evidence after both sides have been reassembled.
    track.meta.pop("corner_setups", None)
    track.meta.pop("corner_conflicts", None)
    preserve_prefix(track,previous,first)
    if last<n:
        track.copy_camera(previous, last, n)
        for field in ("flags","source","xy","sigma","z","disputes"):
            getattr(track,field)[last:]=getattr(previous,field)[last:]
        track.repairs.extend([[r[0],max(r[1],last),r[2],*r[3:]] for r in previous.repairs if r[2]>last])
    # Never publish a teleport on a newly joined edge. Reject the uncertain
    # changed endpoint, not the valid existing sample on either flank.
    supported=track.supported
    dt=np.linalg.norm(np.diff(track.xy,axis=0),axis=-1)
    for t,j in zip(*np.nonzero((dt>np.array([2.99]*22+[7.39])) & supported[1:] &
                               supported[:-1] & ~track.boundaries[1:,None]),strict=True):
        k=t if first<=t<last else t+1
        if not first<=k<last:
            continue
        track.source[k,j]=REFERENCE
        track.sigma[k,j]=255
        track.disputes[k]|=np.uint32(1<<int(j))
        if j==22:
            track.flags[k] &= np.uint8(255 ^ AIR)
            track.z[k]=np.nan
    # Discard provenance for any joined endpoint demoted to display-only.
    repairs=[]
    for slot,a,b,*detail in track.repairs:
        for i,k in runs(track.source[a:b,slot] != REFERENCE):
            repairs.append([slot,int(a+i),int(a+k),*detail])
    track.repairs=repairs
    _splice_diagnostics(track, previous, first, last)
    corner_sites.splice(track, previous, current_corners, first, last)
    corner_audit.splice(track, previous, current_conflicts, first, last)
    return track.validate()


def reconstruct(obs,media,*,previous=None,pulse=lambda:None):
    """Freeze only an unchanged source prefix. The new suffix uses the full context.

    The solver remains free to use both flanks of an occlusion. A local
    correction must never move a previously published player in another phase.
    """
    if not media:
        raise ValueError("Source fingerprint required")
    current=fingerprints(obs)
    split,end=changed_window(previous,obs,current,media) if previous is not None else (0,len(obs.live))
    if split==len(obs.live):
        return previous,{"reused":split}
    track,timings=solve(obs,pulse=pulse)
    track.meta.update(media=media,solver=algorithm(),input_ticks=base64.b64encode(current).decode("ascii"))
    if split or end<len(track.pts):
        splice(track,previous,split,end)
        timings.update(reused=split,resumed=end)
    return track,timings


def previous_record(c,ctx,source,kind,media):
    row=c.execute("""SELECT revision_sha,timeline_path,timeline_sha FROM video_active
        JOIN match_video_runs USING(match_id,revision_sha) WHERE match_id=? AND roster_sha=?
          AND source_key=? AND source_type=? AND source_revision=?
          AND json_extract(evidence_json,'$.diagnostics.origin')='presentation'""",
        (ctx["mid"],ctx["sha"],source,kind,media)).fetchone()
    if row and row[1]==f"timelines/{ctx['mid']}/{row[0]}.npz":
        return row[1:]


def load_previous(root,record):
    if not record:
        return
    root=Path(root).resolve()
    p=root/record[0]
    if p.resolve(strict=True)!=p or not p.is_relative_to(root):
        raise ValueError("Previous timeline redirected")
    return Timeline.load(p,record[1])
