"""Use the five real exposures around a decision to check close contacts.

The 6 Hz trajectory selects the neighborhood. A camera peak must agree with
that selected ball, with measured feet and with the presentation clock. An
interpolated foot is never itself a new identity or a control observation.
"""
from dataclasses import dataclass
from hashlib import sha256
from weakref import ref

import numpy as np

from ..tracking.ball import ground
from ..tracking.timeline import CAMERA_OK


def grounded(track,direct,barrier,boundary):
    """Return unique measured owners and contested ticks that break control.

    All supported players compete for a touch, even a disputed player or one
    with an unknown name. A rival missing exactly at a reception can also
    deny the touch if an adjacent observation puts them within reach.
    """
    available=track.supported
    supported=available[:,:22]
    dist=np.linalg.norm(track.xy[:,:22]-track.xy[:,22:23],axis=-1)
    # A missing ball can have a finite display reference. It already
    # interrupts control, but cannot establish a contest at that pixel.
    dist[~(supported & available[:,22,None])]=np.inf
    first,second=np.argsort(dist,axis=1,kind="stable")[:,:2].T
    tick=np.arange(len(first))
    nearest=dist[tick,first]
    rival=dist[tick,second]
    contested=(nearest<=1.7)&(rival<=nearest+.53)
    disputed=((track.disputes>>first)&1)!=0
    for delta in (-1,1):
        i=tick[(~barrier)&(nearest<=1.7)&(~supported.all(1))]
        i=i[(i+delta>=0)&(i+delta<len(first))]
        i=i[~boundary[np.maximum(i,i+delta)]]
        if not len(i):
            continue
        j=i+delta
        lost=~supported[i]&supported[j]
        d=np.linalg.norm(track.xy[j,:22]-track.xy[i,22:23],axis=-1)
        contested[i]|=(lost&(d<2.4)).any(1)
    unique=((nearest<=1.7)&~barrier&~contested&direct[tick,22]&direct[tick,first]&~disputed)
    return np.where(unique,first,-1),contested|((nearest<=1.7)&disputed)


def camera_carry(track,obs,t,j):
    """Recheck a short approach using three distinct camera body measurements.

    An anonymous graph can leave a body unused at a close encounter. We
    require a unique measured boot and matching ball ray in *each* exposure.
    A disputed return can support a team trajectory, never the actor's name.
    No estimated foot supplies a location or fills in for a missed exposure.
    """
    if (obs is None or obs.meta.get("clock")!="presentation" or t<2
            or t>=len(track.pts) or not 0<=j<22):
        return
    ix=np.arange(t-2,t+1)
    if (len(obs.pts)!=5*len(track.pts) or obs.meta.get("match_id")!=track.meta["match_id"]
            or list(obs.meta.get("timebase",()))!=list(track.meta["timebase"])
            or not np.array_equal(obs.pts[5*ix+2],track.pts[ix])):
        return
    dt=np.diff(track.pts[ix])*np.divide(*track.meta["timebase"])
    if (np.any((dt<.08)|(dt>.245)) or not np.all(track.flags[ix]&CAMERA_OK)
            or track.boundaries[ix[1:]].any() or track.contact_blocked[ix].any()
            or not track.direct[ix,22].all() or not track.direct[t,j]
            or not track.supported[ix,j].all() or (track.disputes[t]>>j)&1):
        return
    a=np.arange(3)
    pose=track.pose()[ix,None,:]
    target=track.xy[ix,22]
    bodies=obs.bodies[ix]
    feet=ground(bodies[:,:,:2],pose)
    d=np.linalg.norm(feet-target[:,None,:],axis=2)
    d[(bodies[:,:,3]<.57)|(bodies[:,:,2]<15)|~np.isfinite(d)]=np.inf
    selected=d.argmin(1)
    nearest=d[a,selected]
    if np.any(nearest>1.36) or np.any(np.partition(d,1,axis=1)[:,1]<nearest+.50):
        return
    boot=feet[a,selected]
    sizes=bodies[a,selected,2]
    if (sizes.max()>1.4*sizes.min() or
            np.any(np.linalg.norm(boot-track.xy[ix,j],axis=1)>1.3)
            or np.any(np.linalg.norm(np.diff(boot,axis=0),axis=1)>10.5*dt+.35)):
        return
    # A crossing trajectory must not inherit the nearest runner.
    rel=boot-target
    if (np.linalg.norm(np.diff(rel,axis=0),axis=1)>1.65).any():
        return
    supported=track.supported[ix,:22].copy()
    supported[:,j]=False
    other=np.linalg.norm(track.xy[ix,:22]-target[:,None,:],axis=2)
    if np.any(supported&(other<nearest[:,None]+.48)):
        return
    peaks=obs.ball[5*ix+2]
    rays=ground(peaks[:,:,:2],pose)
    cost=np.linalg.norm(rays-target[:,None,:],axis=2)
    cost[(peaks[:,:,2]<.50)|~np.isfinite(cost)]=np.inf
    k=cost.argmin(1)
    err=cost[a,k]
    if (np.any(err>.95) or np.count_nonzero(peaks[a,k,2]>=.65)<2
            or np.any(np.linalg.norm(rays[a,k]-boot,axis=1)>1.85)):
        return
    rival=np.linalg.norm(rays-rays[a,k,None,:],axis=2)>.65
    if np.any(rival&(cost<err[:,None]+.50)):
        return
    return "team" if np.any((track.disputes[ix]>>j)&1) else "slot"


@dataclass(slots=True)
class FootReadings:
    """Actual source references on the 30 Hz clock. Missing indices are -1."""
    ray: np.ndarray
    body: np.ndarray
    boot: np.ndarray
    slot: np.ndarray
    contested: np.ndarray
    body_clock: np.ndarray
    verified: np.ndarray | None
    _context: tuple | None = None
    _digest: bytes | None = None
    _floor_ref: ref | None = None


def _distance(delta):
    return np.sqrt(delta[..., 0]**2+delta[..., 1]**2)


def _signature(track, source, view):
    """Hash mutable inputs before sharing a scan within one optical view."""
    digest = sha256()
    for data in (track.pts, track.flags, track.source, track.xy, track.z, track.disputes,
                 track.camera, getattr(track, "yaw", None), source.ball, source.bodies,
                 getattr(source, "contact_feet", None), getattr(source, "live", None),
                 getattr(source, "cut", None), view.pose, view.times, view.quality,
                 view.floor, view.group, view.radar_ok):
        if data is not None:
            digest.update(str((data.dtype.str, data.shape)).encode("ascii"))
            digest.update(np.ascontiguousarray(data))
    return digest.digest()


def bound_feet(track, source, view, trace):
    """Reuse only an unchanged scan of these exact inputs and optical view."""
    if trace is None:
        return measured_feet(track, source, view)
    if (trace.cadence != (2 if view.legacy else 1)
            or not np.array_equal(trace.timestamps, view.times, equal_nan=True)):
        raise ValueError("Contact trace belongs to another exposure clock")
    key = (id(track), id(source), id(view), id(view.floor))
    cached = trace.readings
    if (cached is not None and cached._context == key and cached._floor_ref is not None
            and cached._floor_ref() is view.floor):
        if cached._digest != _signature(track, source, view):
            raise ValueError("Contact evidence changed after camera registration")
        return cached
    result = measured_feet(track, source, view)
    result._context = key
    result._digest = _signature(track, source, view)
    result._floor_ref = ref(view.floor)
    for array in (result.ray, result.body, result.boot, result.slot, result.contested,
                  result.body_clock, result.verified):
        if array is not None:
            array.flags.writeable = False
    trace.readings = result
    return result


def measured_feet(track, source, view):
    """Match a real ball and a real body at the same camera exposure.

    The 6 Hz trajectory selects a neighbourhood only. A slot requires
    unambiguous directly observed endpoints bracketing the measured boot.
    A rival visible on just one side of the bracket can still disqualify it.
    """
    clock, verified = _body_clock(source, view)
    index = np.full(len(clock), -1, np.int16)
    out = FootReadings(index.copy(), index.copy(), np.full((len(index), 2), np.nan, np.float32),
                       index.copy(), np.zeros(len(index), bool), clock, verified)
    direct = track.direct & ((track.disputes[:, None] & (1 << np.arange(23, dtype=np.uint32))) == 0)
    active = direct[:, 22] & ~track.contact_blocked & view.radar_ok
    supported = track.supported
    seconds = track.time
    phases = np.flatnonzero((view.quality >= .58).any(1) & (view.pose[:, 3] < 1.65))
    for start in range(0, len(phases), 1536):
        q = phases[start:start+1536]
        a, part = np.divmod(q-2, 5)
        b = a+(part > 0)
        inside = (a >= 0) & (b < len(active))
        q, a, b = q[inside], a[inside], b[inside]
        same = (active[a] & active[b] & (view.group[q] == view.group[5*a+2])
                & (view.group[q] == view.group[5*b+2]))
        q, a, b = q[same], a[same], b[same]
        if not len(q):
            continue
        dt = seconds[b]-seconds[a]
        u = (view.times[q]-seconds[a])/np.where(dt > .0, dt, 1.)
        target = track.xy[a, 22]+u[:, None]*(track.xy[b, 22]-track.xy[a, 22])
        rays = view.floor[q]
        cost = np.where(view.quality[q] >= .58, _distance(rays-target[:, None]), np.inf)
        row = np.arange(len(q))
        j = cost.argmin(1)
        point = rays[row, j]
        d = cost[row, j]
        different = _distance(rays-point[:, None]) > .60
        rival = np.where(different, cost, np.inf).min(1)
        clear = (d <= 1.40) & (rival > d+.55)
        out.ray[q[clear]] = j[clear]
        keep = clear & clock[q]
        if not keep.any():
            continue
        q, a, b, u, j, point, target = (v[keep] for v in (q, a, b, u, j, point, target))
        bodies = _body_rows(source, q, view.legacy)
        row = np.arange(len(q))
        feet = ground(bodies[:, :, :2], view.pose[q, None])
        gap = _distance(feet-point[:, None])
        pixel = source.ball[q, j, :2]
        ratio = (bodies[..., :2]-pixel[:, None])/np.maximum(12., bodies[..., 2:3])
        x, y = ratio.transpose(2, 0, 1)
        h, strength = bodies[..., 2], bodies[..., 3]
        valid = ((strength >= .45) & (h >= 14.) & (h <= 95.) & np.isfinite(gap))
        close = valid & (abs(x) <= .51) & (y >= -.23) & (y <= .28) & (gap <= 1.34)
        eligible = close & (strength >= .57) & (gap <= 1.20)
        k = np.where(eligible, gap, np.inf).argmin(1)
        best = gap[row, k]
        use = eligible[row, k]
        if verified is not None:
            side = q%5 != 2
            use[side] &= verified[q[side], k[side]]
        competing = valid & (gap < best[:, None]+.48)
        competing[row, k] = False
        contested = competing.any(1)
        out.contested[q] = use & contested
        keep = use & ~contested
        if not keep.any():
            continue
        boot = feet[row, k]
        target = target[keep]
        q, a, b, u, k, boot, point, best = (v[keep] for v in (q, a, b, u, k, boot, point, best))
        out.body[q] = k
        out.boot[q] = boot
        row = np.arange(len(q))
        left, right = track.xy[a, :22], track.xy[b, :22]
        players = left+u[:, None, None]*(right-left)
        both = supported[a, :22] & supported[b, :22]
        gap = np.where(both, _distance(players-boot[:, None]), np.inf)
        slot = gap.argmin(1)
        nearest = gap[row, slot]
        local = (direct[a, slot] & direct[b, slot] & (nearest <= 1.28))
        for end in (a, b):
            distance = _distance(track.xy[end, slot]-boot)
            delta = abs(seconds[end]-view.times[q])
            local &= distance <= 1.23+10.*delta
        other = both.copy()
        other[row, slot] = False
        to_ball = _distance(players-point[:, None])
        clash = (other & ((gap < nearest[:, None]+.52)
                          | (to_ball < np.maximum(best, to_ball[row, slot])[:, None]+.48))).any(1)
        selected = _distance(players-target[:, None])
        local &= selected[row, slot] <= 1.7
        clash |= (other & (selected < selected[row, slot, None]+.53)).any(1)
        # Occlusions on one flank must not suppress a measured challenger.
        for end in (a, b):
            single = supported[end, :22] & ~both
            reach = 1.65+8.5*abs(seconds[end]-view.times[q])
            distance = _distance(track.xy[end, :22]-point[:, None])
            clash |= (single & (distance < reach[:, None])).any(1)
        centre = q//5
        for sign in (-1, 1):
            adjacent = np.clip(centre+sign, 0, len(active)-1)
            live = view.group[q] == view.group[5*adjacent+2]
            missing = ~supported[centre, :22] & supported[adjacent, :22]
            distance = _distance(track.xy[adjacent, :22]-point[:, None])
            clash |= live & (missing & (distance < 2.4)).any(1)
        out.contested[q] |= local & clash
        good = local & ~clash
        out.slot[q[good]] = slot[good]
    if verified is not None:
        out.contested |= _repeated_feet(source.contact_feet) & (out.ray >= 0)
    return out


@dataclass
class Trace:
    owner: np.ndarray
    ball: np.ndarray
    timestamps: np.ndarray
    cadence: int = 1
    peaks: object | None = None
    readings: FootReadings | None = None

    @property
    def measured(self):
        return None if self.readings is None else self.readings.slot

    @property
    def contested(self):
        return None if self.readings is None else self.readings.contested

    def support(self,t,j):
        hits=self.owner[5*t:5*t+5]==j
        if self.cadence==2:
            # The older detector observed bodies on even frames only. Odd
            # centres need both adjacent measured feet and a real ball ray.
            if t%2:
                return bool(hits[1] and hits[3] and np.isfinite(self.ball[5*t+2]).all())
            return bool(hits[0] and hits[2] and hits[4])
        # A centre, plus independent observations before and after it.
        return bool(hits[2] and hits[:2].any() and hits[3:].any())

    def intervening(self,a,b,left,right):
        first=5*a+3
        last=5*b+2
        if last-first<2:
            return False
        slots=self.owner[first:last]
        stride=self.cadence
        start=slots[:-stride]
        pair=(start>=0)&(start==slots[stride:])&(start!=left)&(start!=right)
        if not pair.any():
            return False
        # Short clean observation of another foot between established
        # endpoints. Do not silently attribute a relay to the original passer.
        ts=self.timestamps[first:last]
        delta=ts[stride:]-ts[:-stride]
        return bool(np.any(pair & (delta>0) & (delta<.051*stride)))


def _repeated_feet(extra):
    """Repeated detections at one subpixel location cannot verify a clock."""
    repeated = np.zeros(len(extra), bool)
    phases = np.flatnonzero((extra[:, :, 3] >= .45).sum(1) > 1)
    if len(phases):
        a, b = np.triu_indices(extra.shape[1], 1)
        rows = extra[phases]
        valid = (rows[:, a, 3] >= .45) & (rows[:, b, 3] >= .45)
        same = np.max(abs(rows[:, a, :3]-rows[:, b, :3]), axis=2) < .5
        repeated[phases] = (same & valid).any(1)
    return repeated


def _witness(source, view):
    """Check withheld extra feet against two genuine 6 Hz body detections."""
    extra = getattr(source, "contact_feet", None)
    if view.legacy or extra is None:
        return None
    good = np.zeros(extra.shape[:2], bool)
    test = np.zeros_like(good)
    strong = np.zeros_like(good)
    repeated = _repeated_feet(extra)
    raw_q, raw_k = np.nonzero((extra[:, :, 3] >= .50) & ~repeated[:, None])
    for begin in range(0, len(raw_q), 1024):
        q, k = raw_q[begin:begin+1024], raw_k[begin:begin+1024]
        lo = (q-2)//5
        keep = (lo >= 0) & (lo+1 < len(source.bodies))
        q, k, lo = q[keep], k[keep], lo[keep]
        first, last = lo*5+2, lo*5+7
        visible = ((view.group[first] == view.group[last]) & (view.group[first] == view.group[q])
                   & (view.quality[q].max(1) >= .48))
        q, k, first, last = (v[visible] for v in (q, k, first, last))
        if not len(q):
            continue
        row = np.arange(len(q))
        p = extra[q, k]
        boot = ground(p[:, :2], view.pose[q])
        endpoints, nearest, clearance, heights = [], [], [], []
        for end in (first, last):
            bodies = source.bodies[end//5]
            feet = ground(bodies[:, :, :2], view.pose[end, None])
            h = bodies[:, :, 2]
            distance = _distance(feet-boot[:, None])
            possible = ((bodies[:, :, 3] >= .48) & (h >= .73*p[:, 2, None])
                        & (h <= 1.37*p[:, 2, None]) & np.isfinite(distance))
            cost = np.where(possible, distance, np.inf)
            chosen = cost.argmin(1)
            best = cost[row, chosen]
            endpoints.append(feet[row, chosen])
            heights.append(h[row, chosen])
            nearest.append(best-10.5*abs(view.times[q]-view.times[end]))
            second = np.partition(cost, 1, axis=1)[:, 1]
            clearance.append(np.minimum(second, 30.)-best)
        span = view.times[last]-view.times[first]
        r = (view.times[q]-view.times[first])/span
        delta = endpoints[1]-endpoints[0]
        err = _distance(boot-endpoints[0]-r[:, None]*delta)
        travel = _distance(delta)-10.5*span
        shift = abs((heights[0]+r*(heights[1]-heights[0]))/p[:, 2]-1.)
        valid = ((err < .55) & (travel < .32) & (shift < .18)
                 & (np.maximum(*nearest) < .42) & (np.minimum(*clearance) > .35))
        good[q[valid], k[valid]] = True
        test[q, k] = p[:, 3] >= .57
        strong[q, k] = valid & (err < .35) & test[q, k]
    # One coincidence near the screen centre is not a clock check. At least
    # three distinct phases and a majority of neighbouring boots must agree
    # to within 35 cm. Neither the ball trajectory nor a name is used here.
    count = np.stack((test.sum(1), strong.sum(1), strong.any(1)), axis=1)
    cumulative = np.vstack((np.zeros((1, 3), np.int64), np.cumsum(count, axis=0)))
    q = np.arange(len(extra))
    first = np.maximum.accumulate(np.where(np.r_[True, np.diff(view.group) != 0], q, 0))
    last = np.minimum.accumulate(np.where(np.r_[np.diff(view.group) != 0, True], q+1, len(q))[::-1])[::-1]
    # The short window tests local continuity. The longer window prevents
    # a group of similar boots hiding a persistent phase offset. Both stop
    # at gaps and shot boundaries, regardless of available colour or names.
    for radius in (30, 60):
        start = np.maximum(first, q-radius)
        stop = np.minimum(last, q+radius+1)
        total, aligned, phases = (cumulative[stop]-cumulative[start]).T
        good &= ((phases >= 3) & (2*aligned > total))[:, None]
    return good


def _body_clock(source, view):
    """Mark actual body exposures, including segment-local extra phases."""
    q = np.arange(len(source.ball))
    if view.legacy:
        return q%2 == 0, None
    regular = q%5 == 2
    extra = getattr(source, "contact_feet", None)
    if extra is None:
        return regular, None
    source._check_feet()
    verified = _witness(source, view)
    return regular | verified.any(1), verified


def _body_rows(source, q, legacy):
    """Gather x, y, height and confidence without resampling any player."""
    if legacy:
        return source.bodies[q//2, :, :4]
    regular = q%5 == 2
    if regular.all():
        return source.bodies[q//5, :, :4]
    rows = np.zeros((len(q), 32, 4), np.float32)
    rows[regular] = source.bodies[q[regular]//5, :, :4]
    rows[~regular, :8] = source.contact_feet[q[~regular]]
    return rows


def _feet(track,obs,direct):
    """Associate observed camera feet with unique directly measured slots."""
    n=len(track.pts)
    first=np.full((n,22,2),np.nan,np.float32)
    bodies=obs.bodies
    valid=track.supported
    measured=np.flatnonzero(track.live & ((track.flags&CAMERA_OK)!=0))
    cameras=track.pose()
    for k in range(0,len(measured),192):
        t=measured[k:k+192]
        feet=ground(bodies[t,:,:2],cameras[t,None,:])
        ok=(bodies[t,:,3]>=.57)&(bodies[t,:,2]>=15)
        delta=track.xy[t,:22,None,:]-feet[:,None]
        cost=np.square(delta).sum(3)
        cost[~np.isfinite(cost)|~ok[:,None,:]|~valid[t,:22,None]]=np.inf
        rank=cost.argmin(2)
        row=np.arange(len(t))[:,None]
        slot=np.arange(22)
        near=cost[row,slot,rank]
        alternatives=np.partition(cost,1,axis=1)[:,1,:][row,rank]
        match=(direct[t,:22] & (near<=1.35**2) &
               (cost.argmin(1)[row,rank]==slot) & (alternatives>(np.sqrt(near)+.49)**2))
        first[t]=np.where(match[:,:,None],feet[row,rank],np.nan)
    return first


def trace(track,obs,*,view=None):
    """Match measured ball exposures to bracketed camera feet in world metres."""
    n=len(track.pts)
    if obs is None or obs.meta.get("clock")!="presentation":
        return None
    if (len(obs.pts)!=5*n or obs.meta["match_id"]!=track.meta["match_id"] or
            list(obs.meta["timebase"])!=list(track.meta["timebase"])):
        raise ValueError("Contact clock does not belong to this track")
    missing=np.iinfo(np.int64).min
    if np.any((obs.pts[2::5]!=missing)&(obs.pts[2::5]!=track.pts)):
        raise ValueError("Contact centres do not share the selected timestamps")
    origins=track.meta.get("origin_pts",track.pts[0])
    num,den=track.meta["timebase"]
    seconds=np.where(obs.pts==missing,np.nan,(obs.pts.astype(float)-origins)*num/den)
    owner=np.full(5*n,-1,np.int16)
    coordinates=np.full((5*n,2),np.nan,np.float32)
    result=Trace(owner,coordinates,seconds)
    if getattr(obs, 'contact_feet', None) is not None:
        from . import goal_motion
        if view is None:
            view=goal_motion._view(track,obs)
        else:
            times, legacy=goal_motion._clock(track,obs)
            if legacy or view.legacy or not np.array_equal(view.times,times,equal_nan=True):
                raise ValueError("Contact phases belong to another exposure clock")
        bound_feet(track,obs,view,result)
    direct=track.direct&((track.disputes[:,None]&(1<<np.arange(23,dtype=np.uint32)))==0)
    stable=(direct[:,22]&~track.contact_blocked&((track.flags&CAMERA_OK)!=0))
    seen=track.time
    intervals=np.flatnonzero(stable[1:]&stable[:-1]&~track.boundaries[1:]&
                             (np.diff(seen)>=.08)&(np.diff(seen)<=.245))
    if not len(intervals):
        return result
    feet=_feet(track,obs,direct)
    supported=track.supported
    cameras=track.pose()
    for off in range(0,len(intervals),320):
        a=np.repeat(intervals[off:off+320],6)
        b=a+1
        ix=5*a+2+np.tile(np.arange(6),len(a)//6)
        r=(seconds[ix]-seen[a])/(seen[b]-seen[a])
        valid=np.isfinite(r)&(r>=-1e-5)&(r<=1.00001)
        if not valid.any():
            continue
        a,b,ix,r=(x[valid] for x in (a,b,ix,r))
        blend=lambda arr: arr[a]+(arr[b]-arr[a])*r.reshape((-1,)+(1,)*(arr.ndim-1))
        pose=blend(cameras)
        peak=obs.ball[ix]
        rays=ground(peak[:,:,:2],pose[:,None,:])
        target=blend(track.xy[:,22])
        cost=np.linalg.norm(rays-target[:,None,:],axis=2)
        cost[(peak[:,:,2]<.57)|~np.isfinite(cost)]=np.inf
        row=np.arange(len(ix))
        j=cost.argmin(1)
        ball=rays[row,j]
        d=cost[row,j]
        separate=np.linalg.norm(rays-ball[:,None,:],axis=2)>.60
        other=np.where(separate,cost,np.inf).min(1)
        visible=(d<=1.45)&(other>d+.55)
        coordinates[ix[visible]]=ball[visible]
        # Any supported rival can make a contact ambiguous, including one
        # with obscured identity. Both endpoints must witness the chosen boot.
        tracked=blend(track.xy[:,:22])
        points=blend(feet)
        dist=np.linalg.norm(points-ball[:,None,:],axis=2)
        dist[~np.isfinite(dist)]=np.inf
        slot=dist.argmin(1)
        nearest=dist[row,slot]
        contest=np.linalg.norm(tracked-ball[:,None,:],axis=2)
        rivals=supported[a,:22]&supported[b,:22]
        rivals[row,slot]=False
        runner=np.where(rivals,contest,np.inf).min(1)
        clear=(visible&(nearest<=1.16)&(runner>nearest+.52))
        owner[ix[clear]]=slot[clear]
    return result


def redirections(track):
    """A directly observed turn or abrupt stop at a third foot vetoes attribution."""
    n=len(track.pts)
    conflict=np.zeros((n,22),bool)
    if n<3:
        return conflict
    direct=track.direct
    good=direct[:,22]&~track.contact_blocked
    eligible=(good[:-2]&good[1:-1]&good[2:]&~track.boundaries[1:-1]&~track.boundaries[2:])
    travel=np.diff(track.xy[:,22],axis=0)
    seconds=np.diff(track.time)
    speed=np.linalg.norm(travel,axis=1)/np.maximum(.001,seconds)
    change=(travel[1:]*travel[:-1]).sum(1)
    angle=change<.63*(np.linalg.norm(travel[1:],axis=1)*np.linalg.norm(travel[:-1],axis=1))
    changed=(speed[:-1]>=5.8)&((speed[1:]<speed[:-1]*.45) | (angle&(speed[1:]>=3.5)))
    t=np.flatnonzero(eligible&changed)+1
    d=np.linalg.norm(track.xy[t,:22]-track.xy[t,22:23],axis=2)
    conflict[t]=(d<1.22)&direct[t,:22]
    return conflict
