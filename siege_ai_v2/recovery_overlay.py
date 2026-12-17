"""Learn stationary ball-detector clutter from distant parts of one broadcast."""
from collections import Counter,defaultdict


def recurring_pixels(rows,live):
    """Only mask recurring HUD peaks in screen margins, never centre play.

    One aggregate vote per 10-second period and pixel. Require observations
    in multiple separated periods and a stationary local maximum. A real
    ball crossing this mask is unobservable by the camera during the overlap.
    """
    periods=defaultdict(set)
    totals=Counter()
    active=set()
    for i,r in enumerate(rows):
        if not live[i//5]:continue
        active.add(i//300)
        for x,y,q in r[1]:
            if q<.55 or not (y<=78 or y>=465 or x<28 or x>932):continue
            key=(x,y)
            totals[key]+=1
            periods[key].add(i//300)
    out=[]
    for xy,n in totals.most_common():
        bins=periods[xy]
        if (len(bins)<max(6,len(active)*.15) or max(bins)-min(bins)<10
                or n<max(90,2*len(active))):
            continue
        if any(abs(x-xy[0])<=4.5 and abs(y-xy[1])<=4.5 for x,y in out):
            continue
        out.append(xy)
    return out


def remove(rows,live):
    """Create a derived view. Preserve all original detector measurements."""
    if len(rows)//5>len(live):
        raise ValueError("different source duration")
    blocked=recurring_pixels(rows,live)
    if not blocked:
        return rows,dict(centres=[],rejected=0)
    filtered=[]
    rejected=0
    for row in rows:
        new=[p for p in row[1] if not any(abs(x-p[0])<=5 and abs(y-p[1])<=5 for x,y in blocked)]
        rejected+=len(row[1])-len(new)
        filtered.append([row[0],new,*row[2:]])
    return filtered,dict(centres=blocked,rejected=rejected)
