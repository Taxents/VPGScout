"""Estimate apparent vertical displacement in pitch coordinates, not metric altitude."""
import numpy as np
from .replay_motion import distance,between


def airborne(scene,cam):
    """Infer a flight from a coherent HUD track and an elevated camera arc.

    The HUD locates the ground footprint. In a short interval between two
    sightings, model the projected height bias as a linear term plus a
    nonnegative quadratic arch. A real pass also needs horizontal agreement.
    Return rejected ground projections, never synthetic camera readings.
    """
    hud=scene.radar_ball
    flight={}
    seen=[]
    for i,ok in enumerate(scene.live):
        if not ok or i in scene.cuts or i in (scene.stops or ()):
            seen=[]
        if not ok or not hud[i] or i in (scene.stops or ()):continue
        seen=[a for a in seen if i-a<=14]
        for a in reversed(seen):
            dt=i-a
            if dt<3:continue
            travel=distance(hud[a],hud[i])
            if not 1.1*dt<=travel<=6.5*dt:continue
            def chord(t):
                return between(hud[a][:2],hud[i][:2],(t-a)/dt)
            # A spurious blip beyond reach of both anchors cannot refute
            # the intervening arc. Retain all physically plausible conflicts.
            if any(distance(hud[t],chord(t))>3.2 and
                   (distance(hud[t],hud[a])<=7.4*(t-a) or distance(hud[t],hud[i])<=7.4*(i-t))
                   for t in seen if t>a):continue
            samples=[]
            for t in range(a,i+1):
                if not cam[t]:continue
                x,y=chord(t)
                dx,dy=cam[t][0]-x,y-cam[t][1]
                if abs(dx)<5.5 and -3<=dy<=58:
                    samples.append((t,dy))
            if len(samples)<max(3,.5*dt):continue
            if not any(hud[t] and distance(hud[t],chord(t))<=3.2 and dy>=4.5 for t,dy in samples):continue
            u=np.array([(t-a)/dt for t,_ in samples])
            y=np.array([v for _,v in samples])
            design=np.column_stack((1-u,u,4*u*(1-u)))
            params=np.linalg.lstsq(design,y,rcond=None)[0]
            # Landing can precede the next HUD sample. Fit the descending
            # arc up to impact and truncate negative projected heights.
            if params[1]<-4 and u[-1]<1 and y[-1]<2 and len(y)>=5 and y[-2]>6:
                params[1]=0
                params[[0,2]]=np.linalg.lstsq(design[:-1,[0,2]],y[:-1],rcond=None)[0]
            if params[2]<-2 or min(params[:2])<-4 or max(params)>65:continue
            if np.median(abs(design@params-y))>1.8 or max(y)<6:continue
            for t in range(a,i+1):
                v=(t-a)/dt
                lift=(1-v)*params[0]+v*params[1]+4*v*(1-v)*params[2]
                if lift>3 and (not cam[t] or chord(t)[1]-cam[t][1]>2):
                    flight[t]=(a,i,round(float(lift),3))
            break
        seen.append(i)
    return flight
