"""Resolve club catalogue entries, then check both HUD tags on the public VOD."""
from contextlib import closing
import json
import re
import unicodedata
from .scouting_audit import reader


def candidates(db,mid,vod=None):
    """The desktop and CLI use exactly the same channel and roster rules."""
    from pathlib import Path
    sql=Path(__file__).resolve().parents[1]/"siege-studio"/"src"/"scouting_sources.sql"
    with closing(reader(db)) as c:
        match=c.execute("""SELECT 1 FROM fixtures WHERE match_id=? AND status='complete'
                        AND is_forfeit=0 AND julianday(kickoff_utc)<julianday('now')""",(mid,)).fetchone()
        if not match:raise ValueError("fixture not available")
        sources={}
        for row in c.execute(sql.read_text(encoding="utf8"),(json.dumps([mid]),)):
            key=row["vod"]
            if not key or row["match_id"]!=mid or vod and key!=vod:continue
            sources.setdefault(key,dict(vod=key,length=row["duration"],estimate=max(0,row["offset_s"]),
                               login=row["login"],teams=[row["home"],row["away"]]))
    return list(sources.values())


class SourceRequired(ValueError):
    """The available recordings do not identify a unique source."""


class TagsRequired(ValueError):
    """The scoreboard could not be tied to both clubs."""


class NotPublic(ValueError):
    """No public playback is available for this recording."""


def saved(db,mid,tags=None,vod=None):
    """Prefer one previously screened source and revalidate the current lineup."""
    from .scouting_intake import register,location,load
    valid=[]
    roots=[]
    for path in (db.parent/"scouting-intake").glob("*/source.json"):
        try:
            d=json.loads(path.read_bytes())
            if d["mid"]!=mid or tags and d["tags"]!=list(tags) or vod and d["vod"]!=vod:continue
            spec=register(db,mid,d["vod"],d["start"],d["duration"],d["tags"])
            if path.parent!=location(db,spec):continue
            load(spec,path.parent)
            valid.append((spec["vod"],spec["start"],spec["duration"],spec["tags"]))
            roots.append(path.parent)
        except (KeyError,ValueError,OSError,TypeError):
            continue
    if len(valid)>1:
        from .scouting_report_cache import reported_revision,selected,hash_file
        revision=reported_revision(db,mid)
        if revision:
            matches=[v for v,p in zip(valid,roots) if (p/"active.txt").is_file() and selected(p)==revision
                     and hash_file(p/revision/"timeline.json")==revision]
            if len(matches)==1:return matches[0]
        raise SourceRequired("multiple saved broadcasts require a specific window")
    return valid[0] if valid else None


def existing(db,mid,tags,vod=None):
    result=saved(db,mid,tags,vod)
    return result[:3] if result else None


def condensed(team):
    """Keep the first letter, then remove following vowels from the club name."""
    plain=unicodedata.normalize("NFKD",team).encode("ascii","ignore").decode("ascii").upper()
    compact=re.sub("[^A-Z0-9]","",plain)
    short=(compact[:1]+re.sub("[AEIOU]","",compact[1:]))[:3]
    return short if len(short)==3 else ""


def club_forms(name,registered=None):
    """Include compact display tags and preserve case boundaries in joined names."""
    from .coverage import aliases
    clean=unicodedata.normalize("NFKD",name).encode("ascii","ignore").decode("ascii")
    words=re.findall("[A-Z0-9]+",re.sub(r"([a-z])([A-Z])",r"\1 \2",clean).upper())
    tags=aliases(name,condensed(name))
    if registered:tags.add(registered.upper())
    if words:
        lead=words[0]
        consonants=lead[0]+re.sub("[AEIOU]","",lead[1:])
        # A HUD may abbreviate a secondary name, e.g. Noir Nexo -> NXO.
        # These only propose openings. Both tags, the clock and the final
        # score still have to agree with the same fixture.
        for word in words:
            if len(word)<4 or word in {"CLUB","TEAM","UNITED","ESPORTS","SPORTS","FOOTBALL"}:
                continue
            short=word[0]+re.sub("[AEIOU]","",word[1:])
            if len(short)>=3:
                tags.update((short[:3],short[0]+short[-2:]))
            if len(short)==2:
                tags.add(short)
                if word[-1] in "AEIOU":tags.add(short+word[-1])
        if len(consonants)>=3:tags.add(consonants[0]+consonants[-1])
        if len(words)>=2:
            tags.update((lead[:2]+words[1][0],lead[0]+words[1][0]))
            if len(words[1])==1 and len(consonants)>=2:
                tags.add(consonants[:2]+words[1])
    return {t for t in tags if t.isascii() and t.isalnum() and 2<=len(t)<=4}


def confirmed_tags(db, c, match):
    """Recover a non-obvious abbreviation from a published, complete scoreboard.

    Only propose tags. A previous game supplies neither this game's start nor
    its score. Conflicting histories, other clubs with the same tag and
    unresolved sources must abstain.
    """
    from collections import defaultdict
    from pathlib import Path
    from .scouting_refresh import digest
    from .scout_evidence import validate_cues
    data=Path(db).parent
    forms=defaultdict(set)
    if "season" not in match.keys() or not match["season"]:
        return {}
    def boards():
        yield from (data/"scouting-intake").glob("*/source.json")
        yield from (data/"scouting-reconstructions").glob("*/scoreboard.json")
    for path in boards():
        pointer=path.parent/"active.txt"
        if not pointer.is_file():
            continue
        try:
            raw=json.loads(path.read_bytes())
            mid=raw["mid"]
            if type(mid) is not int or mid<=0:
                continue
            other=c.execute("""SELECT * FROM fixtures WHERE match_id=? AND status='complete'
                AND is_forfeit=0 AND season=? AND julianday(kickoff_utc)<julianday('now')
                AND abs(julianday(kickoff_utc)-julianday(?))<=35""",
                (mid,match["season"],match["kickoff_utc"])).fetchone()
            if not other:
                continue
            folder=data/"scouting-evidence"/str(mid)
            published=json.loads((folder/"refresh.json").read_bytes())
            revision=pointer.read_text(encoding="ascii")
            if (not re.fullmatch("[a-f0-9]{64}",revision) or published.get("staging_only")
                    or published["fixture"]!=mid or published["revision"]!=revision
                    or digest(folder/"insights.json")!=published["files"]["insights.json"]):
                continue
            info=json.loads((folder/"insights.json").read_bytes())
            board=raw["coverage"]
            tags=board["scoreboard"]
            if (info["revision"]!=revision or info["fixture"]!=mid or info["fps"]!=6
                    or info["score"]!=raw["expected"] or board.get("clock_reset")
                    or not 1<=raw["frames"]<=10800 or not isinstance(tags,list) or len(tags)!=2
                    or tags[0]==tags[1] or any(not re.fullmatch("[A-Z0-9]{2,4}",tag) for tag in tags)
                    or (path.name=="source.json" and (board.get("verified") is not True or tags!=raw["tags"]))):
                continue
            validate_cues(raw, dict(id=mid,vod=info["vod"],start=info["start"],fps=6,
                                    frames=range(raw["frames"])),other)
            for side,tag in zip(("home","away"),tags):
                forms[other[side+"_slug"],other[side+"_team"]].add(tag)
        except (OSError,ValueError,TypeError,KeyError,IndexError,OverflowError,AttributeError):
            continue
    return {club:tags for club,tags in forms.items() if club[0] and len(tags)==1}


def fixture_tags(db,mid):
    """Exclude tags of other opponents the two clubs met in the broadcast window."""
    with closing(reader(db)) as c:
        match=c.execute("SELECT * FROM fixtures WHERE match_id=?",(mid,)).fetchone()
        if not match:raise SourceRequired("unknown fixture")
        known={(r[0],r[1]):r[2] for r in c.execute("SELECT team_slug,team_name,team_abbr FROM clubs")}
        def clubs(row):
            return [(row[side+"_slug"],row[side+"_team"]) for side in ("home","away")]
        target=clubs(match)
        history=confirmed_tags(db,c,match)
        def choices(club):
            return club_forms(club[1],known.get(club))|history.get(club,set())
        slugs=[club[0] for club in target]
        exclude=set()
        for row in c.execute("""SELECT * FROM fixtures WHERE match_id<>? AND is_forfeit=0
                AND abs(julianday(kickoff_utc)-julianday(?))<=.25
                AND (home_slug IN (?,?) OR away_slug IN (?,?))""",
                (mid,match["kickoff_utc"],*slugs,*slugs)):
            for other in clubs(row):
                if other not in target:exclude.update(choices(other))
    return [choices(club)-exclude for club in target]


def match_tags(teams,supplied=(),*,forms=None):
    """Avoid shared initials and generic HUD labels during automatic lookup."""
    if supplied:
        if len(supplied)!=2 or supplied[0]==supplied[1] or any(
                not s.isascii() or not s.isalnum() or not 2<=len(s)<=4 for s in supplied):
            raise TagsRequired("two different tags required")
        return [{s} for s in supplied]
    home,away=forms if forms is not None else (club_forms(name) for name in teams)
    generic={"VPG","FC","FCT","CF","ES","EA","FIFA","FC27","TEAM","CLUB","PRO","CPU","XI"}
    return [home-away-generic,away-home-generic]


def automatic_duration(read, start, length, tags):
    """Follow a still-advancing second-half clock through stoppage time.

    A final score can already be visible several minutes before full time.
    Look only for the same two tags. A frozen display, a replay with an
    earlier time or a single noisy observation cannot extend the window.
    """
    limit = min(1800, length-start)
    base = min(1020, limit)
    if limit <= base:
        return base
    last = None
    endpoint = base
    # Two probes near the old endpoint. If the HUD is temporarily hidden,
    # allow a short gap to the first read just beyond it.
    for offset in range(base-17, limit, 12):
        if (last is None and offset>base+12) or (last and offset-last[0]>36):
            break
        try:
            value = read(start+offset)
        except (StopIteration, EOFError):
            break
        if not value or tuple(value[1:]) != tuple(tags):
            continue
        clock = value[0]
        if not 60*60 <= clock <= 110*60:
            continue
        if last:
            gap = clock-last[1]
            if gap <= 0 or gap>12*(offset-last[0]):
                continue
            endpoint = max(endpoint, min(limit, offset+24))
        last = (offset, clock)
    return endpoint


def _lobby_matches_teams(text, teams):
    """Match full club names on FC 27 kit-selection / pre-match intro screens."""
    if not text or not teams or len(teams) < 2:
        return False
    from difflib import SequenceMatcher
    generic = {"fc", "cf", "sc", "ac", "esports", "esport", "gaming", "club", "team", "pro", "clubs", "united", "city", "vpg", "xi"}
    norm_text = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    if not norm_text:
        return False
    words = norm_text.split()

    def team_hit(name):
        clean = re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).strip()
        if not clean:
            return False
        if len(clean) >= 3 and clean in norm_text:
            return True
        tokens = [w for w in clean.split() if len(w) >= 3 and w not in generic]
        if not tokens:
            tokens = [w for w in clean.split() if len(w) >= 2]
        if not tokens:
            return False
        for tok in tokens:
            if tok in words:
                return True
            if len(tok) >= 4 and any(SequenceMatcher(None, tok, w).ratio() >= 0.80 for w in words if abs(len(w) - len(tok)) <= 2):
                return True
        return False

    hits = sum(1 for t in teams[:2] if team_hit(t))
    return hits >= 2 or (hits == 1 and any(w in norm_text for w in ("kit", "select", "ready", "home", "away", "captain", "lobby", "lineup")))


def discover(read,item,tags=(),window=None,*,read_lobby=None):
    """Use later evidence to revisit a missed opening, never to assume a kickoff.

    Search coarse timestamps nearest the scheduled match. A real, matching clock
    late in the first half can propose extra early timestamps. Demand three
    consistent readings before full capture, including one in the first 13 min.
    When 3-letter tags do not match, optionally validate full club names on the
    kit-selection screen and require a full (>=8 min real-time) advancing match
    immediately afterward to protect against lobby back-outs.
    """
    allowed=match_tags(item["teams"],tags,forms=item.get("forms"))
    if not all(allowed):raise TagsRequired("ambiguous club tags")
    offset=item["estimate"]
    lo=max(0,offset-900)
    hi=min(item["length"]-360,offset+2700)
    if window is not None:
        offset=lo=window[0]
        hi=min(window[0]+window[1]-300,lo+180)
    log={}
    def board(t, relaxed=False, any_tags=False):
        if not lo<=t<=min(item["length"]-1,hi+45):return
        if t not in log:log[t]=read(t)
        obs=log[t]
        if not obs or not (0<=obs[0]<=99*60) or obs[1]==obs[2]:
            return
        if any_tags:
            return obs
        strict_hit = (obs[1] in allowed[0] and obs[2] in allowed[1]) or (obs[1] in allowed[1] and obs[2] in allowed[0])
        if strict_hit:
            return obs
        if relaxed and (obs[1] in allowed[0] or obs[2] in allowed[1] or obs[1] in allowed[1] or obs[2] in allowed[0]):
            return obs
    def confirm(t,obs,relaxed=False,any_tags=False):
        samples={t:obs[0]}
        for delta in (10,-10,20,-20,30,-30,45,-45):
            u=t+delta
            q=board(u,relaxed=relaxed,any_tags=any_tags)
            if (not q or q[1:]!=obs[1:] or
                    not all(1<=(q[0]-v)/(u-z)<=12 for z,v in samples.items())):
                continue
            samples[u]=q[0]
            if len(samples)==3:return samples
    def late(u):
        if u not in log:log[u]=read(u)
        return log[u]
    for relaxed in (False, True):
        pending=sorted(range(lo,hi+1,90),key=lambda t:abs(t-offset-120))
        visited=set()
        revisits=[]
        while pending:
            t=pending.pop(0)
            if t in visited:continue
            visited.add(t)
            obs=board(t,relaxed=relaxed)
            if not obs:continue
            if 13*60<obs[0]<=44*60 and len(revisits)<2:
                guess=round(t-obs[0]/6.5)
                if not any(abs(guess-r)<35 for r in revisits):
                    revisits.append(guess)
                    pending[:0]=[u for u in (guess+60,guess+30,guess+85) if lo<=u<=hi]
            if obs[0]>13*60 or not (samples:=confirm(t,obs,relaxed=relaxed)):continue
            start=min(samples)
            clock=samples[start]
            for earlier in range(start-20,max(lo-1,start-161),-20):
                prev=board(earlier,relaxed=relaxed)
                if (not prev or prev[1:]!=obs[1:] or
                        not 1<=(clock-prev[0])/(start-earlier)<=12):break
                start,clock=earlier,prev[0]
                if clock<60:break
            kickoff=max(0,start-int(clock/5)-25)
            start,duration=window or (kickoff,automatic_duration(late,kickoff,item["length"],obs[1:]))
            if duration<480:
                if window is not None:
                    raise SourceRequired("insufficient recording after kickoff")
                continue
            return item["vod"],start,duration,list(obs[1:])
    # Pass 3: Kit-selection / pre-match full club name validation with back-out protection.
    if read_lobby is not None and window is None and item.get("teams"):
        lobby_ts=sorted(range(lo,hi+1,60),key=lambda t:abs(t-offset))
        for t_lobby in lobby_ts:
            if log.get(t_lobby) is not None:
                continue
            try:
                text=read_lobby(t_lobby)
            except (StopIteration, EOFError):
                continue
            if not _lobby_matches_teams(text, item["teams"]):
                continue
            # Require a real advancing match (>= 8 min real time) starting right after kit selection.
            # If teams backed out after a disconnect, duration < 480 rejects the false start
            # and we keep scanning forward for the restarted match.
            for probe in (t_lobby+60, t_lobby+120, t_lobby+180, t_lobby+240, t_lobby+300):
                obs=board(probe, any_tags=True)
                if not obs or obs[0]>13*60:
                    continue
                samples=confirm(probe, obs, any_tags=True)
                if not samples:
                    continue
                start=min(samples)
                clock=samples[start]
                for earlier in range(start-20,max(t_lobby,start-161),-20):
                    prev=board(earlier, any_tags=True)
                    if (not prev or prev[1:]!=obs[1:] or
                            not 1<=(clock-prev[0])/(start-earlier)<=12):break
                    start,clock=earlier,prev[0]
                    if clock<60:break
                kickoff=max(0,start-int(clock/5)-25)
                duration=automatic_duration(late,kickoff,item["length"],obs[1:])
                # Confirm the match actually lasted >= 8 min real time (protects against early back-outs!)
                if duration>=480 and late(kickoff+360) and tuple(late(kickoff+360)[1:])==tuple(obs[1:]):
                    return item["vod"],kickoff,duration,list(obs[1:])
    raise TagsRequired("no matching advancing scoreboard")


def inspect(item,tags=(),window=None):
    from .hls_streamer import resolve_twitch_hls_url,SubOnlyVodError
    from .scouting_name_scan import guard,source_frames
    from .coverage import board_position,read_board
    from rapidocr_onnxruntime import RapidOCR
    from urllib.error import HTTPError
    guard()
    try:
        url,_=resolve_twitch_hls_url(item["vod"],prefer_height=720)
    except SubOnlyVodError as e:
        raise NotPublic("restricted broadcast") from e
    except HTTPError as e:
        if e.code in (401,403,404,410):raise NotPublic("recording not publicly available") from e
        raise
    ocr=RapidOCR(intra_op_num_threads=2,inter_op_num_threads=1,use_angle_cls=False)
    def read(t):
        guard()
        with closing(source_frames(url,t,1)) as source:
            return read_board(board_position(next(source)),ocr)
    def read_lobby(t):
        guard()
        with closing(source_frames(url,t,1)) as source:
            frame=next(source)
        h,w=frame.shape[:2]
        crop=frame[int(h*0.10):int(h*0.52),int(w*0.05):int(w*0.95)]
        res,_=ocr(crop)
        if not res:
            return ""
        return " ".join(str(r[1]) for r in res if len(r)>=2 and r[1])
    return discover(read,item,tags,window,read_lobby=read_lobby)


def resolve(db,mid,tags=(),vod=None,window=None,*,inspector=None):
    """Resolve ID-only, explicit VOD and explicit time range requests."""
    from .scouting_name_scan import guard
    from .scouting_intake import register
    guard()
    supplied=[s.upper() for s in tags]
    if supplied==["AUTO","AUTO"]:supplied=[]
    if supplied:match_tags((),supplied)
    if vod is not None and (not vod.isascii() or not vod.isdigit() or not 1<=len(vod)<=16 or int(vod)==0):
        raise SourceRequired("invalid VOD")
    if window:
        if not vod:raise SourceRequired("exact times require a VOD")
        # Validate even a manually specified request before opening a stream.
        spec=register(db,mid,vod,*window,supplied or ["AA","BB"])
        if supplied:return vod,*window,supplied
        choices=[dict(teams=spec["teams"],estimate=window[0],length=sum(window),vod=vod)]
    else:
        reuse=saved(db,mid,supplied,vod)
        if reuse:return reuse
        choices=candidates(db,mid,vod)
        if not choices:raise SourceRequired("no linked recording overlaps this fixture")
        # The catalogue is a hint. In particular a recording that began after
        # kickoff may still be the right one if this match was delayed.
        choices=[z for z in choices if z["length"]>=480]
    if not choices or len(choices)>4:raise SourceRequired("select a single linked source")
    leads=[]
    unavailable=0
    forms=None if supplied else fixture_tags(db,mid)
    for item in choices:
        if inspector is None:
            print("Checking broadcast",item["vod"],flush=True)
        try:
            leads.append((inspector or inspect)(dict(item,forms=forms),supplied,window))
        except TagsRequired:continue
        except NotPublic:unavailable+=1
    if unavailable==len(choices):raise NotPublic("no public recording")
    if not leads:raise TagsRequired("no unambiguous scoreboard evidence")
    if len(leads)!=1:raise SourceRequired("more than one matching feed. Specify the VOD")
    return leads[0]


def locate(db,mid,tags,vod=None):
    return resolve(db,mid,tags,vod)[:3]
