"""Use the two complete formations flanking a short in-game dissolve."""
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist
from .timeline import CUT, ORIGIN, SCALE
from .smoother import runs
from .registration import trusted_radar


def links(a, b, radius):
    p, team_a = a
    q, team_b = b
    if not len(p) or not len(q):
        return 0
    distance = cdist(p, q)
    distance[team_a[:,None]!=team_b[None,:]]=999.
    # Prefer the largest possible matching before comparing its residuals.
    i,j = linear_sum_assignment(np.where(distance<radius,distance,1e3))
    return int(np.count_nonzero(distance[i,j]<radius))


def detect(track, obs):
    radar=trusted_radar(track,obs.radar)
    q=radar[:,:,2:4]
    high=q.max(2)>180
    side=q.argmax(2)
    count=high.sum(1)
    yes=(high&(side==1)).sum(1)
    foot=(obs.bodies[:,:,3]>.55).sum(1)
    n=len(foot)
    visible=track.live
    shot=np.cumsum(track.boundaries)
    enough=(count>=13)&(count<=27)&(np.minimum(yes,count-yes)>=4)&visible
    uncertain=(~enough|(foot>=25))&visible
    cache={}
    def dots(t):
        if t not in cache:
            p=(radar[t,high[t],:2]-ORIGIN)*SCALE
            cache[t]=p,side[t,high[t]]
        return cache[t]
    def stable(t,direction):
        j=t+direction
        if not (0<=j<n and shot[t]==shot[j] and enough[t] and count[j]>=9):
            return False
        shared=links(dots(t),dots(j),2.6)
        return shared>=.75*min(count[t],count[j]) and shared>=.56*count[t]
    result=[]
    for lo,hi in runs(uncertain):
        if hi-lo>8 or lo==0 or hi==n or shot[lo-1]!=shot[hi]:
            continue
        # A player who runs past the camera or a weak radar alone is not a
        # position reset. Look for an independent change in the camera layer.
        interval=foot[lo-1:hi+1]
        if interval.max()<23 and np.ptp(interval)<7:
            continue
        a=next((t for t in range(int(lo)-1,max(-1,int(lo)-4),-1)
                if shot[t]==shot[lo] and stable(t,-1)),None)
        b=next((t for t in range(int(hi),min(n,int(hi)+3))
                if shot[t]==shot[lo] and stable(t,1)),None)
        if a is None or b is None or b-a>9:
            continue
        m=min(count[a],count[b])
        before,after=foot[a],foot[b]
        spike=foot[a+1:b].max()>max(22,max(before,after)+4)
        turnover=abs(before-after)>=max(7,.38*max(before,after))
        if not (spike or turnover):
            continue
        if count[a+1:b].min()>.72*m:
            continue
        previous,following=dots(a),dots(b)
        close=links(previous,following,3.)
        near=links(previous,following,5.5)
        if close>.45*m or near>.69*m:
            continue
        # The first HUD that resembles the new formation breaks continuity.
        # The rows between the two independent flanks may contain ghosts.
        pivot=b
        for t in range(a+1,b):
            current=dots(t)
            new=links(current,following,3.)
            old=links(current,previous,3.)
            if new>=3 and new>old:
                pivot=t
                break
        if result and result[-1][2]>=a:
            continue
        result.append([int(a+1),int(pivot),int(b)])
    return result


def kickoff_wipes(track, obs, camera, candidates):
    """Confirm an apparent goal-to-halfway cut with the two measured formations.

    Several compatible field surveys on each side are a prerequisite. Even
    then, a pan to midfield alone must not break player continuity. Look for
    a centre setup and a material turnover in the independent minimap layer.
    """
    from .ball import ground

    accepted = []
    if not candidates:
        return accepted
    radar = trusted_radar(track, obs.radar)
    q = radar[:, :, 2:4]
    high = q.max(2) > 171
    side = q.argmax(2)
    count = high.sum(1)
    other = (high & (side == 1)).sum(1)
    strong = ((count >= 12) & (count <= 28) &
              (np.minimum(other, count-other) >= 3) & track.live)
    shot = np.cumsum(track.boundaries)
    good = np.flatnonzero(strong)
    n = len(shot)

    def formation(t):
        return (radar[t, high[t], :2]-ORIGIN)*SCALE, side[t, high[t]]

    for left, right in candidates:
        if not (1 <= left < right < n-1 and right-left <= 9 and
                shot[left-1] == shot[right+1] and
                abs(camera[left, 0]-52.5) > 30. and
                abs(camera[right, 0]-52.5) < 4.):
            continue
        # The radar may fade for several seconds during the transition.
        i = np.searchsorted(good, left, side='right')-1
        j = np.searchsorted(good, right)
        if i < 0 or j == len(good):
            continue
        a, b = good[i], good[j]
        if max(left-a, b-right) > 54 or shot[a] != shot[b]:
            continue
        before, after = formation(a), formation(b)
        common = min(count[a], count[b])
        if links(before, after, 3.) > .30*common or links(before, after, 5.5) > .45*common:
            continue
        # Require a central crop with real, separated players on both
        # sides of the halfway stripe, for more than a single exposure.
        t = np.arange(right, min(right+12, n))
        centre = ((shot[t] == shot[right]) & track.live[t] &
                  (abs(camera[t, 0]-52.5) < 2.5) & (abs(camera[t, 1]-34.) < 10.))
        if centre.sum() < 3:
            continue
        t = t[centre]
        bodies = obs.bodies[t]
        valid = ((bodies[:, :, 3] > .58) & (bodies[:, :, 0] > 30.) &
                 (bodies[:, :, 0] < 930.) & (bodies[:, :, 1] > 65.) &
                 (bodies[:, :, 1] < 476.))
        xy = ground(bodies[:, :, :2], camera[t, None])
        valid &= ((xy[:, :, 0] > 0) & (xy[:, :, 0] < 105) &
                  (xy[:, :, 1] > 0) & (xy[:, :, 1] < 68))
        left_half = (valid & (xy[:, :, 0] < 51.)).sum(1)
        right_half = (valid & (xy[:, :, 0] > 54.)).sum(1)
        shape = (valid.sum(1) >= 6) & (left_half >= 2) & (right_half >= 2)
        if shape.sum() >= 3:
            accepted.append([int(left+1), int(right), int(right)])
    return accepted


def apply(track, obs):
    """Split the graph without adding or removing live camera time."""
    from .goal_changes import detect as goal_changes

    intervals = list(track.meta.pop("field_resets", ()))
    for _, pivot, _ in intervals:
        track.flags[pivot] |= CUT
    for reset in detect(track, obs):
        intervals.append(reset)
        track.flags[reset[1]] |= CUT
    for first, pivot, clear in goal_changes(track, obs):
        if not any(first <= b+2 and clear >= a-2 for a, _, b in intervals):
            intervals.append([first, pivot, clear])
    intervals.sort()
    for first, pivot, clear in intervals:
        track.flags[pivot] |= CUT
        # Both views may be visible during the blend. No individual can
        # inherit evidence from a superimposed position during that period.
        track.disputes[first:clear] |= np.uint32((1 << 22)-1)
    if intervals:
        track.meta["formation_resets"] = intervals
    return intervals

def remove_ghosts(rows, intervals):
    """Keep distinct measured bodies only on the chosen side of a dissolve."""
    for lo,pivot,hi in intervals:
        for t in range(lo,hi):
            anchor=lo-1 if t<pivot else hi
            step=-1 if t<pivot else 1
            far=anchor+step
            groups=[]
            for side in (0,1):
                p=rows[t][side]
                a=rows[anchor][side]
                b=rows[far][side]
                if not len(p) or not len(a) or not len(b):
                    groups.append(p[:0])
                    continue
                d=cdist(a[:,:2],b[:,:2])
                near=(d<1.8)&(b[:,2]>.65)[None]
                confirmed=(a[:,2]>.65)&(near.sum(1)==1)
                distance=cdist(p[:,:2],a[:,:2])
                links=(distance<1.25+.35*min(abs(t-anchor),3))&confirmed[None]
                keep=((p[:,2]>.58)&(links.sum(1)==1)&
                      ((links.sum(0)==1)[None]&links).any(1))
                groups.append(p[keep])
            rows[t]=tuple(groups)
