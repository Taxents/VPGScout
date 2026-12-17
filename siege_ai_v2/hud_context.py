"""Describe simultaneous losses in the review. Do not edit the live mask or any evidence."""


def annotate(data,coverage):
    tr=data.get('tracking') or {}
    m=data.get('motion') or {}
    if (m.get('analysis_eligible') is not False or not data.get('track_key') or
        m.get('track_key')!=data['track_key'] or tr.get('fps')!=6):return []
    frames=tr['frames']
    cuts=set(m['boundaries'])
    live=set(m['live_samples'])
    changes=coverage.get('score_changes') or []
    clocks=coverage.get('clock_timeline') or []
    result=[]
    i=0
    while i<len(frames):
        a=i
        while (i<len(frames) and i in live and (i==a or i not in cuts)
               and not frames[i]['team'] and not frames[i]['other']):
            i+=1
        if a==i:
            i+=1
            continue
        if i-a<4:continue
        start,end=a/6,(i-1)/6
        context='unreadable'
        goal=None
        if coverage.get('teams_match') and coverage.get('clock_complete') and not coverage.get('clock_reset'):
            nearby=[s for s in changes if start-1<=s['timestamp_s']<=end+1]
            previous=[s for s in changes if 1<start-s['timestamp_s']<=18]
            # Require a return from excluded footage, so a later overlapping
            # dropout during ordinary play is not labelled a restart.
            boundary=a==0 or a-1 not in live
            if len(nearby)==1:
                context='score_change'
                goal=nearby[0]['score']
            elif boundary and any(start<=t<=end and clock in (0,2700) for t,clock in clocks):
                context='half_start'
            elif boundary and len(previous)==1 and all(j not in live for j in range(a-6,a)):
                context='after_goal'
                goal=previous[0]['score']
        result.append(dict(first=a,last=i-1,context=context,score=goal))
    m['hud_losses']=result
    return result
