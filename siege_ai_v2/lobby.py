"""Fixture-scoped roster and Clubs Pick Position screen evidence."""
import re
from collections import Counter,defaultdict
import cv2
import numpy as np
from rapidfuzz.fuzz import ratio

ROLES=set("GK LB LCB CB RCB RB LWB RWB LDM CDM RDM LM LCM CM RCM RM LAM CAM RAM LW LF LST ST RST RF RW CF".split())


def roster(c,mid,clubs):
    players=[]
    for uid,name,team,role,idx,form in c.execute("""SELECT vpg_user_id,username,team_name,position,position_idx,team_formation
        FROM player_matches WHERE match_id=? AND is_forfeit=0 ORDER BY team_name,position_idx,vpg_user_id""",(mid,)):
        if team not in clubs or not uid or uid<1 or not name:
            continue
        players.append(dict(uid=uid,name=name,role=role,idx=idx,formation=form,side=clubs.index(team)))
    if len(set(p['uid'] for p in players))!=len(players):
        raise ValueError('Duplicate fixture participant')
    return players


def positions(frame):
    """Locate blue position badges geometrically before spending any OCR time."""
    if frame.shape[:2]!=(720,1280):
        frame=cv2.resize(frame,(1280,720))
    mask=cv2.inRange(cv2.cvtColor(frame,cv2.COLOR_BGR2HSV),(88,150,115),(122,255,255))
    out=[]
    for x,y,w,h,n in cv2.connectedComponentsWithStats(cv2.dilate(mask,np.ones((3,7),np.uint8)))[2][1:].tolist():
        if 245<x<1020 and 155<y<604 and 11<=w<=52 and 8<=h<=19:
            out.append((x+w//2,y+h//2))
        elif abs(x+w//2-645)<=5 and 598<=y<=603 and 16<=w<=32 and 3<=h<8:
            # The bench strip can clip the GK badge in a three-back lobby.
            # Geometry proposes the card, the full role caption must confirm it.
            out.append((x+w//2,608))
    if not 8<=len(out)<=19 or not any(abs(x-645)<30 and y>=580 for x,y in out):
        return []
    return out


def read_lobby(frame,ocr):
    if frame.shape[:2]!=(720,1280):
        frame=cv2.resize(frame,(1280,720))
    points=positions(frame)
    if not points:return []
    def lines(dy,w):
        parts=[cv2.resize(frame[y+dy-10:y+dy+10,x-w:x+w],None,fx=3,fy=3,interpolation=cv2.INTER_CUBIC) for x,y in points]
        return ocr.text_recognizer(parts)[0]
    roles=list(lines(0,23))
    for j,((x,y),(s,c)) in enumerate(zip(points,roles,strict=True)):
        if y==608 and s.strip().upper()!='GK':
            text,q=ocr.text_recognizer([cv2.resize(frame[539:559,x-43:x+43],None,fx=3,fy=3)])[0][0]
            roles[j]=('GK',q) if text.strip().casefold()=='goalkeeper' and q>=.7 else ('',0.)
        elif s.strip().upper() in ('LS','RS') and y<=235:
            roles[j]=(s.strip().upper()+'T',c)
    if sum(s.strip().upper() in ROLES for s,c in roles)<8:return []
    names=lines(-92,40)
    slots=[]
    for (x,y),(s,c),(text,q) in zip(points,roles,names):
        role=s.strip().upper()
        if role not in ROLES or c<.4:continue
        slots.append(dict(role=role,x=x,y=y,tag=text.strip() if q>=.45 else '',quality=round(float(q),3)))
    if len(slots)>11 or len({s['role'] for s in slots})!=len(slots) or not any(s['role']=='GK' for s in slots):
        return []
    return slots


def key(s):
    return re.sub('[^a-z0-9]','',s.casefold())


def names(p,handles):
    yield 'vpg',p['name']
    if handles:
        yield from handles.get(p['uid'],{}).items()


def match_slot(tag,players,handles=None,*,slot_role=None):
    # A scrolling nameplate often shows only a 4+ char prefix/middle fragment.
    # If that fragment uniquely matches ONE participant on the roster (especially
    # matching the lobby role), accept it as a partial match unless a full scroll overrides it.
    value=key(tag)
    if len(value)<4 or value.isdigit():return None
    # 1. Exact/unique substring match across the match roster (handles scrolling lobby cards!)
    sub_hits=[]
    for p in players:
        matched=False
        for _,raw in names(p,handles):
            name=key(raw)
            if name and (value in name or (len(name)>=4 and name in value)):
                matched=True
                break
        if matched:
            sub_hits.append(p)
    if len(sub_hits)==1:
        return sub_hits[0]['uid']
    if len(sub_hits)>1 and slot_role:
        role_hits=[p for p in sub_hits if str(p.get('role','')).upper()==str(slot_role).upper()]
        if len(role_hits)==1:
            return role_hits[0]['uid']

    # 2. Fuzzy fallback for OCR character slips
    ranked=[]
    for p in players:
        score=0.
        for _,raw in names(p,handles):
            name=key(raw)
            score=max(score,ratio(name,value))
            if len(value)>=5 and value in name:score=max(score,91.)
        if slot_role and str(p.get('role','')).upper()==str(slot_role).upper():
            score+=4.
        ranked.append((score,p['uid']))
    ranked.sort(reverse=True)
    if not ranked or ranked[0][0]<79 or (len(ranked)>1 and ranked[0][0]-ranked[1][0]<12):
        return None
    return ranked[0][1]


def _match_source(tag, player, handles=None):
    """Return the handle source ('vpg'/'psn'/'xbox'/'origin') if tag is a substring of one."""
    value = key(tag)
    if len(value) < 4:
        return None
    for src, raw in names(player, handles):
        name = key(raw)
        if name and (value in name or (len(name) >= 4 and name in value)):
            return src
    return None


def resolve(samples,players,handles=None):
    """Identify a side by multiple distinct lineup matches, then retain evidence per role.

    Uses full exact scroll matches first; falls back to unique partial-substring matches
    when a scrolling nameplate is clipped across >=2 independent windows (>=2s apart)
    and unambiguously identifies one roster participant on the same handle source.
    """
    by_uid={p['uid']:p for p in players}
    if len(by_uid)!=len(players):raise ValueError('Duplicate fixture participant')
    variants=defaultdict(list)
    for t,slots in samples:
        for slot in slots:
            variants[slot['role']].append((t,slot,match_slot(slot['tag'],players,handles,slot_role=slot['role'])))
    hints={}
    for role,rows in variants.items():
        ids={uid for _,_,uid in rows if uid}
        if len(ids)==1:hints[role]=ids.pop()
    counts=Counter(hints.values())
    hints={k:v for k,v in hints.items() if counts[v]==1}
    sides=Counter(by_uid[u]['side'] for u in hints.values())
    if not sides or max(sides.values())<3 or len(sides)>1:return None
    side=sides.most_common(1)[0][0]
    out=[]
    for role,rows in variants.items():
        uid=hints.get(role)
        exact={}
        partial={}
        if uid:
            for t,s,u in sorted(rows,key=lambda row:row[0]):
                if u!=uid or s.get('quality',1)<=.50:continue
                tag_str=s['tag'].strip()
                match=next((k for k,name in names(by_uid[uid],handles)
                            if name.casefold()==tag_str.casefold()),None)
                if match is not None and not any(abs(t-prev)<2 for prev in exact):
                    exact[t]=match
                # Track clipped scrolling fragments on the same handle source (strictly shorter
                # than the full handle so typo/punctuation variants don't masquerade as scrolls)
                psrc=_match_source(tag_str,by_uid[uid],handles)
                if psrc is not None and match is None:
                    full_name=next((name for k,name in names(by_uid[uid],handles) if k==psrc),'')
                    if len(key(tag_str))<len(key(full_name)) and not any(abs(t-prev)<2 for prev in partial):
                        partial[t]=psrc
        tags=list(dict.fromkeys(s['tag'] for _,s,_ in rows if s['tag']))
        source,n=Counter(exact.values()).most_common(1)[0] if exact else (None,0)
        psource,pn=Counter(partial.values()).most_common(1)[0] if partial else (None,0)
        # Prefer full exact scroll (n>=2); otherwise accept unique partial-substring match
        # across >=2 independent windows when the scrolling nameplate is clipped.
        if n>=2:
            accepted_uid=uid
            match_mode="exact"
        elif uid and pn>=2:
            accepted_uid=uid
            match_mode="partial_unique"
        else:
            accepted_uid=None
            match_mode="none"
        out.append(dict(role=role,tags=tags,uid=accepted_uid,match_mode=match_mode,
                        suggestion=uid,exact_reads=n,partial_reads=pn,
                        x=rows[-1][1]['x'],y=rows[-1][1]['y'],
                        handle_source=source if match_mode=="exact" else (psource if match_mode=="partial_unique" else None),
                        exact_times=[t for t,k in exact.items() if k==source],
                        partial_times=[t for t,k in partial.items() if k==psource]))
        if uid is None and any(u for _,_,u in rows):
            out[-1]['conflict']=True
    mark_candidates(out,variants,players,handles,side)
    return dict(side=side,slots=out,times=[t for t,_ in samples],distinct_matches=len(hints))


def mark_candidates(slots,variants,players,handles,side):
    """Keep OCR ambiguity explicit. Only a separate, review-only clip candidate."""
    if len(slots)!=11 or len({s['role'] for s in slots})!=11:return
    members={p['uid'] for p in players if p['side']==side}
    confirmed={s['uid'] for s in slots if s.get('uid')}
    if len(members)!=11 or len(confirmed)!=10 or not confirmed<members:return
    slot=next(s for s in slots if not s.get('uid'))
    uid=slot.get('suggestion')
    if uid not in members-confirmed or slot.get('conflict') or len(slot['tags'])!=1:return
    tag=slot['tags'][0]
    if len(tag)<5 or not tag.endswith('1'):return
    # Compare against every participant, including platform aliases. Do not
    # resolve colliding confusables, punctuation differences or partial handles.
    prefix=tag[:-1].casefold()
    matches={(p['uid'],name) for p in players for _,name in names(p,handles)
             if name and name[:-1].casefold()==prefix and name[-1] in 'lI1iL'}
    if len(matches)!=1:return
    who,name=matches.pop()
    if who!=uid or name[-1] not in 'lI':return
    times=[]
    for t,s,u in sorted(variants[slot['role']],key=lambda v:v[0]):
        if not s['tag']:continue
        if u!=uid or s.get('stroke')!='straight' or s.get('quality',0)<.6 or not s.get('stitched'):return
        # A known numeral on another card in this very window is a font control.
        control=any(p['uid'] in confirmed and t in p['exact_times'] and
                    any(a==t and v==p['uid'] and c.get('stroke')=='one' and c['tag'].endswith('1')
                        for a,c,v in variants[p['role']]) for p in slots)
        if control and (not times or t-times[-1]>=2):times.append(t)
    if len(times)>=3:
        slot['visual_candidate']=dict(uid=uid,times=times,reason='Ambiguous final letter')


def later_cards(early,late):
    """Use only the last shape if the formation changed. A swap stays ambiguous."""
    if not early or not late:return late or early
    before={s['role']:(s['x'],s['y']) for s in early[0][1]}
    after={s['role']:(s['x'],s['y']) for s in late[0][1]}
    if before.keys()!=after.keys() or any(
            abs(x-after[k][0])>3 or abs(y-after[k][1])>3 for k,(x,y) in before.items()):
        return late
    # Keep contradictory evidence so resolve() refuses to bind a changed role.
    return late+early


def inspect(frames,players,progress=None,handles=None,load_handles=None):
    """frames yields (absolute source seconds, BGR image) latest first."""
    if len(players)<3:return None
    ocr=None
    samples=[]
    for t,frame in frames:
        if progress:progress()
        if not positions(frame):continue
        if ocr is None:
            from rapidocr_onnxruntime import RapidOCR
            ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,use_angle_cls=False)
        slots=read_lobby(frame,ocr)
        if not slots:continue
        if samples and {s['role'] for s in samples[0][1]}!={s['role'] for s in slots}:
            break
        samples.append((t,slots))
        if len(samples)==3:break
    if samples and handles is None and load_handles:handles=load_handles()
    return resolve(samples,players,handles)


def probe(url,offset,players,progress=None,load_handles=None):
    """Keep the lobby probe independent of the actual kickoff, audio and coverage timeline."""
    from .hls_streamer import find_ffmpeg_exe
    import subprocess
    from .lobby_scroll import sequence,samples
    handles=None
    if offset>=8:
        early=max(0,int(offset)-73)
        duration=min(12,int(offset)-early)
        votes=samples(sequence(url,early,duration),progress)
        durations={t:4 for t,_ in votes}
        if int(offset)>=early+duration+12 and (len(votes)<2 or any(not s['tag'] for s in votes[0][1]) or len(votes[0][1])<11):
            later=samples(sequence(url,max(early+duration,int(offset)-48)),progress,seconds=2)
            durations.update({t:2 for t,_ in later})
            votes=later_cards(votes,later)
        if len(votes)>=2:
            handles=load_handles() if load_handles else {}
            lobby=resolve(votes,players,handles)
            if lobby:
                lobby.update(method='scroll',durations=[durations[t] for t,_ in votes])
                return lobby
    def frames():
        for dt in (62,67,77,105):
            t=int(offset)-dt
            if t<0:break
            cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','6000000',
                 '-ss',str(t),'-i',url,'-frames:v','1','-an','-vf','scale=1280:720','-pix_fmt','bgr24','-f','rawvideo','pipe:1']
            try:
                proc=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=10,
                    creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            except subprocess.TimeoutExpired:continue
            if len(proc.stdout)==1280*720*3:
                yield t,np.frombuffer(proc.stdout,np.uint8).reshape((720,1280,3))
    return inspect(frames(),players,progress,handles=handles,load_handles=load_handles)
