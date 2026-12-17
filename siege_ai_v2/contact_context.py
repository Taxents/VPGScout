"""Local contact context in camera coordinates. No player ground truth or metre estimates."""
import math


def capture(players,icons,details,controller):
    """Retain opposing-body proximity and active-avatar evidence while the boxes are in memory."""
    samples=[]
    for i,(bodies,labels) in enumerate(zip(players,icons,strict=True)):
        if not details['live'][i]:continue
        point=details['contact_points'][i]
        selected=controller(labels,bodies)
        if not point and not selected:continue
        row=[i,None,None]
        def near(side,x,y,h):
            # Vertical separation is foreshortened in the broadcast view.
            return sum(1 for u,v,r,other in bodies if other!=side and min(r,h)>=14 and
                .65*h<=r<=1.55*h and math.hypot(u-x,(v-y)*1.35)<=1.32*min(r,h))
        if point:row[1]=near(details['contacts'][i],*point)
        if selected:
            side,x,y,h=selected
            row[2]=[side,x,y,h,near(*selected)]
        samples.append(row)
    return samples


def review(detail,segments,spans,events):
    """Keep observable actions separate from inferred changes during occlusion."""
    points={i:(n,marker) for i,n,marker in detail.get('context',[])}
    if not points:return
    ball=detail['ball']
    fps=detail['fps']
    for span in spans:
        observed=[[i,points[i][0]] for i in span['samples'] if i in points and points[i][0] is not None]
        if observed:
            span['nearby_opponents']=observed
    # Include partial-contact spells only as surrounding evidence. Never
    # extend ball positions, credit individuals or add observed control time.
    hits={i:team for team,times in detail['control_spans'] for i in times}
    for e in events:
        a,b=e['first'],e['last']
        if segments[a]!=segments[b]:continue
        side=e['team']
        prior=e['previous_team']
        start=max(0,a-round(2.6*fps))
        end=min(len(ball),b+round(2.6*fps)+1)
        window=[i for i in range(start,end) if segments[i]==segments[b]]
        before=[i for i in window if i<=a and hits.get(i)==prior]
        after=[i for i in window if i>=b and hits.get(i)==side]
        if before:
            before=[i for i in before if not any(hits.get(k)==side for k in range(i,a+1))]
        if after:
            after=[i for i in after if not any(hits.get(k)==prior for k in range(b,i+1))]
        selected={i:points[i][1] for i in window if i in points and points[i][1]}
        crowded=[i for i in window if a-.5*fps<=i<=b+.5*fps and i in points and
                 ((points[i][0] or 0)>0 or (i in selected and selected[i][4]>0))]
        e['context']=dict(nearby=crowded,prior_contacts=before,new_contacts=after)
        if not e['reason'] or not e.get('indicator_samples') or not crowded:continue
        if len(before)<2 or len(after)<2:continue
        u,v=before[-1],after[0]
        if (v-u)>3*fps or (a-u)>1.5*fps or (v-b)>1.5*fps:continue
        if before[-1]-before[-2]>.7*fps or after[1]-after[0]>.7*fps:continue
        if any(hits.get(i) for i in range(u+1,v)):continue
        path=[i for i in range(u,v+1) if ball[i]]
        gaps=[(j-i-1,i,j) for i,j in zip(path,path[1:])]
        if not gaps:continue
        missing,left,right=max(gaps)
        if not .33*fps<=missing<=1.25*fps:continue
        if any(math.dist(ball[i][:2],ball[j][:2])>8+(j-i)*420/fps for i,j in zip(path,path[1:])):continue
        if not any(left-.5*fps<=i<=right+.5*fps for i in crowded):continue
        # The selection cue must actually change teams near this exchange.
        old=[i for i,m in selected.items() if m[0]==prior and a-fps<=i<=a]
        new=[i for i,m in selected.items() if m[0]==side and b<=i<=b+1.5*fps]
        if not old or not new or max(len(old),len(new))<3:continue
        e['occluded_exchange']=dict(last_contact=u,first_contact=v,gap_start=left+1,
            gap_end=right-1,previous_indicator=old[-1],next_indicator=new[0])


def bouncing_approach(ball,segments,first,height,fps):
    """A steep incoming path reverses before a short apparent touch, as on a high bounce."""
    start=first-round(.85*fps)
    if start<0 or segments[start]!=segments[first] or first-start<4:return False
    points=ball[start:first+1]
    if not all(points):return False
    low=max(range(len(points)),key=lambda i:points[i][1])
    if low<2 or low>=len(points)-1:return False
    depth=points[low][1]-points[0][1]
    if depth<2*height or points[low][1]-points[-1][1]<.5*height:return False
    return (max(p[0] for p in points)-min(p[0] for p in points)<.6*height and
            all((q[1]-p[1])*(1 if i<low else -1)>0 for i,(p,q) in enumerate(zip(points,points[1:]))))
