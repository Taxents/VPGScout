"""Source-clock alignment for random access to HLS segments.

A direct seek can begin between decoded keyframes. The fps filter then
pads the time before its first packet with repeated copies of that packet.
Decode through the requested time and trim after sampling instead.
"""
import math


def seek(start,hz):
    if not math.isfinite(start) or start<0 or type(hz)!=int or hz<=0:
        raise ValueError("invalid acquisition time")
    # Seek on whole seconds. A decimal stream seek and a late first packet
    # can each shift output timestamps, even with ample decoding pre-roll.
    begin=max(0,math.floor(start)-6)
    pad=round((start-begin)*hz)
    return begin,f"fps={hz}:start_time=0,trim=start_frame={pad},setpts=PTS-STARTPTS"


def frozen(rows):
    """Count a duplicated prefix using optical flow and the absolute image change."""
    n=0
    for delta,*_ in rows[:120]:
        if delta[-1] or delta[0] or delta[1]:break
        n+=1
    return n


def head(meta,start,rows):
    """Repair a legacy padded boundary. Keep the primary raw blocks immutable.

    Verify the re-read against one second of motion on the far side of the
    join before allowing it to replace observations. Real frozen frames stay
    frozen. The repair itself is part of the hashed recognition block.
    """
    import tempfile
    from pathlib import Path
    from .state_capture import capture,load
    from .scouting_name_scan import guard
    if frozen(rows)<4 or len(rows)<150:return []
    before=min(start//6,1)
    count=5+before
    segment=dict(vod=meta["vod"],start=meta["start"]+start/6-before,frames=range(count*6))
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)
        capture(segment,path,heartbeat=guard)
        observed=load(segment,path)[before*30:]
    if frozen(observed)>=frozen(rows):return []
    # Matching optical flow at a single static instant can be accidental.
    # Require a full second and at least five distinct moving images.
    joint=zip(observed[120:150],rows[120:150],strict=True)
    valid=[a[0][-1] for a,b in joint if a[0]==b[0]]
    if len(valid)<28 or sum(v>.1 for v in valid)<5:return []
    return observed[:120]


def corrected(rows,signals):
    if not signals or not signals.get("repairs"):return rows
    result=rows.copy()
    for start,repair in signals["repairs"].items():
        i=int(start)*5
        if i%1800 or i<0 or i+150>len(rows) or len(repair)!=120 or frozen(rows[i:i+120])<4:
            raise ValueError("unexpected source replacement")
        result[i:i+120]=repair
    return result
