"""Camera-space ball tracks. No extrapolation across missing observations or cuts."""
import math


def select(rows,fps,live,cuts=(),supplemental=None):
    if len(rows)!=len(live) or not math.isfinite(fps) or fps<=0:
        raise ValueError('Bad timeline')
    cuts=set(cuts)
    if any(len(p)==4 for row in rows for p in row):
        primary=[[p[:3] for p in row] for row in rows]
        second=[[[p[0],p[1],p[-1]] for p in row] for row in rows]
        main=_track(primary,fps,live,cuts)
        path=rescue(main,_track(second,fps,live,cuts),fps,live,cuts)
        if supplemental is not None:
            supplemental.extend(i for i,hit in enumerate(path) if hit and not main[i])
        return path
    return _track(rows,fps,live,cuts)


def rescue(path,second,fps,live,cuts):
    """Only add a detected peak between two strong, independent primary observations.
    Interpolation gates a second look. It never supplies a ball position.
    """
    out=list(path)
    cuts=set(cuts)
    for i,hit in enumerate(second):
        if not hit or path[i] or not live[i]:continue
        x,y,q=hit
        if 370<x<590 and y>425:continue
        links=[]
        for sign in (-1,1):
            for step in (1,2):
                if step/fps>.35:break
                k=i+step*sign
                if k<0 or k>=len(path) or not live[k] or max(k,k-sign) in cuts:break
                if path[k]:
                    if math.dist(path[k][:2],(x,y))<=6+step*225/fps:links.append(k)
                    break
        if len(links)==2 and min(path[k][2] for k in links)>=.75 and q>=.4:
            l,r=links
            dest=[path[l][d]+(path[r][d]-path[l][d])*(i-l)/(r-l) for d in (0,1)]
            if math.dist(dest,(x,y))<12:out[i]=hit
    return out


def _track(rows,fps,live,cuts):
    points=[]
    for i,row in enumerate(rows):
        peaks=[]
        if live[i]:
            for x,y,q in sorted(row,key=lambda p:-p[2]):
                if q<.30 or not (0<=x<960 and 0<=y<540 and q<=1):continue
                if all(math.hypot(x-a,y-b)>5 for a,b,_ in peaks):
                    peaks.append((x,y,q))
        points.append(peaks)

    def support(direction):
        """Accumulate short-term evidence from nearby peaks in either direction."""
        scores=[[] for p in points]
        for i in range(len(points))[::direction]:
            for x,y,q in points[i]:
                best=0
                for gap in (1,2):
                    j=i-direction*gap
                    if j<0 or j>=len(points) or not live[j] or max(j,j+direction) in cuts:break
                    dt=gap/fps
                    if dt>.52:break
                    for (a,b,weight),prior in zip(points[j],scores[j]):
                        distance=math.hypot(a-x,b-y)
                        if distance>8+dt*420:continue
                        contribution=(weight-.61)*3.3-.26*(gap-1)-.37*distance/(8+dt*420)
                        best=max(best,contribution+prior*.45)
                scores[i].append(min(1.75,best))
        return scores

    before,after=support(1),support(-1)
    output=[]
    for opts,left,right in zip(points,before,after):
        ranked=sorted([((p[2]-.72)*4+l+r,max(l,r),p) for p,l,r in zip(opts,left,right)],reverse=True)
        if not ranked:
            output.append(None)
            continue
        score,nearby,point=ranked[0]
        if (score<1.38 or nearby<.45 or (len(ranked)>1 and score-ranked[1][0]<.36)):
            output.append(None)
        else:
            output.append(list(point))
    return output
