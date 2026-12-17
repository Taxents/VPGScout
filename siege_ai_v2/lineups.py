"""Validate a match revision before feeding the existing player and rating tables."""
from collections import Counter
from datetime import datetime,timezone
import hashlib
import json
import math
from siege_engine.vpg.taxonomy import norm_pos_group

STATS=("goals","assists","shots","passes_made","tackles_made","interceptions","possession_won",
       "saves","clean_sheet","red_card")
FIELDS=("match_id","username","vpg_user_id","season","league_slug","match_date","team_name","team_slug",
        "opponent","team_formation","team_gf","team_ga","team_result","position","position_idx",
        "position_group","match_rating",*STATS,"is_forfeit")

def schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS lineup_health(
        match_id INTEGER PRIMARY KEY, state TEXT NOT NULL, home_rows INTEGER,away_rows INTEGER,
        checked_utc TEXT NOT NULL, detail TEXT NOT NULL)""")

    c.execute("""CREATE TABLE IF NOT EXISTS lineup_revisions(
        match_id INTEGER NOT NULL, fingerprint TEXT NOT NULL, observed_utc TEXT NOT NULL,
        home_id INTEGER, away_id INTEGER, home_reported INTEGER, away_reported INTEGER,
        status TEXT NOT NULL, evidence_json TEXT NOT NULL, PRIMARY KEY(match_id,fingerprint))""")


def record_revision(c,mid,meta,data,state,observed):
    # Keep only match fields. Do not retain avatar URLs, proof IDs or arbitrary provider values.
    if not isinstance(meta,dict) or str(meta.get('id'))!=str(mid) or not isinstance(data,list):return
    keys=('match_id','user_id','team_id','username','position','position_idx','match_rating',*STATS)
    fields=('id','league_slug','season','datetime','home_id','away_id','home_name','away_name',
            'home_slug','away_slug','home_score','away_score','home_reported','away_reported',
            'home_formation','away_formation','status','forfeit','is_forfeit')
    def keep(obj,keys):
        return {k:obj[k] for k in keys if k in obj and isinstance(obj[k],(int,float,str,bool,type(None)))}
    cleaned=keep(meta,fields)
    rows=[keep(p,keys) for p in data if isinstance(p,dict)]
    rows.sort(key=lambda p:(str(p.get('team_id')),str(p.get('user_id')),str(p.get('username'))))
    raw=json.dumps(dict(meta=cleaned,players=rows),ensure_ascii=False,sort_keys=True,separators=(',',':'))
    fingerprint=hashlib.sha256(raw.encode()).hexdigest()
    def submitted(key):
        value=cleaned.get(key)
        return int(value) if type(value) is bool else None
    c.execute('INSERT OR IGNORE INTO lineup_revisions VALUES(?,?,?,?,?,?,?,?,?)',
              (mid,fingerprint,observed,cleaned.get('home_id'),
               cleaned.get('away_id'),submitted('home_reported'),submitted('away_reported'),state,raw))


def check_existing(c):
    # Older importers marked a match synced after receiving only one team.
    c.execute("""UPDATE fixtures SET data_synced=0 WHERE data_synced=1 AND status='complete'
        AND is_forfeit=0 AND EXISTS (SELECT 1 FROM leagues l WHERE l.league_slug=fixtures.league_slug
        AND l.season=fixtures.season AND l.sync_mode IN ('full_vod','stats_only'))
        AND NOT EXISTS (SELECT 1 FROM player_matches p WHERE p.match_id=fixtures.match_id
        GROUP BY p.match_id HAVING count(*)=22 AND count(DISTINCT CASE WHEN p.vpg_user_id>0
        THEN p.vpg_user_id END)=22 AND sum(p.team_name=fixtures.home_team)=11
        AND sum(p.team_name=fixtures.away_team)=11)""")

def canonical(name):
    return ' '.join((name or '').split()).casefold()


def counter(value,flag=False):
    """Preserve missing counters as SQL NULL. Never round a malformed count."""
    if value is None or value=="":return None
    if type(value) is bool:
        if flag:return int(value)
        raise ValueError("boolean count")
    if isinstance(value,str):
        if not value.isascii() or not value.isdigit():raise ValueError("non-numeric count")
        value=int(value)
    if type(value) not in (int,float) or not 0<=value<=2147483647 or int(value)!=value:
        raise ValueError("invalid count")
    return int(value)


def stage(mid,fixture,meta,data):
    league,season,ko,home,away,hs,aws,hg,ag=fixture
    if not isinstance(meta,dict) or not meta:
        return 'unavailable',[]
    if (str(meta.get('id'))!=str(mid) or meta.get('league_slug',league)!=league or
        str(meta.get('season',season)).lstrip('S')!=str(season).lstrip('S')):
        return 'fixture_conflict',[]
    if meta.get('forfeit') or meta.get('is_forfeit') or meta.get('status') in ('void','cancelled'):
        return 'administrative',[]
    if (meta.get('status')!='complete' or (meta.get('home_score'),meta.get('away_score'))!=(hg,ag)
        or hg is None or ag is None):
        return 'revision_conflict',[]
    if not isinstance(data,list):
        return 'unavailable',[]
    if not data:
        return 'empty',[]
    clubs={}
    for side,team,slug,gf,ga,opp in [('home',home,hs,hg,ag,away),('away',away,aws,ag,hg,home)]:
        cid=meta.get(side+'_id')
        if not cid or cid in clubs:
            return 'club_conflict',[]
        match_slug=meta.get(side+'_slug')
        if canonical(meta.get(side+'_name'))!=canonical(team) and not (match_slug and canonical(match_slug)==canonical(slug)):
            return 'club_conflict',[]
        clubs[cid]=(team,match_slug or slug or '',gf,ga,opp,meta.get(side+'_formation') or '')
    rows=[]
    ids=set()
    handles=set()
    for p in data:
        if not isinstance(p,dict) or str(p.get('match_id'))!=str(mid):
            return 'fixture_conflict',[]
        username=(p.get('username') or '').strip()
        uid=int(p.get('user_id') or 0)
        if uid<=0 or uid in ids or not username or username.casefold() in handles:
            return 'identity_conflict',[]
        ids.add(uid)
        handles.add(username.casefold())
        if p.get('team_id') not in clubs:
            return 'club_conflict',[]
        team,club,gf,ga,opp,form=clubs[p['team_id']]
        pos=p.get('position') or ''
        idx=p.get('position_idx')
        try:
            stats=[counter(p.get(k),k in ("clean_sheet","red_card")) for k in STATS]
            raw=p.get('match_rating')
            rating=None if raw in (None,"") else float(raw)
        except (TypeError,ValueError,OverflowError):
            return 'invalid_data',[]
        if type(raw) is bool or rating is not None and (not math.isfinite(rating) or not 0<=rating<=10):
            return 'invalid_data',[]
        rows.append((mid,username,uid,season,league,ko[:10],team,club,opp,form,gf,ga,
                "W" if gf>ga else "L" if gf<ga else "D",pos,int(idx) if idx is not None else -1,
                norm_pos_group(pos),rating,*stats,0))
    counts=Counter(r[6] for r in rows)
    if max(counts.values())>11:return 'extra_appearances',[]
    return ('complete' if counts[home]==counts[away]==11 else 'partial'),rows

FIXTURE_SQL="""SELECT league_slug,season,kickoff_utc,home_team,away_team,home_slug,away_slug,home_score,away_score
        FROM fixtures WHERE match_id=?"""


def player_list(data):
    if isinstance(data,dict):
        batch=next((data[k] for k in ('data','players','results') if k in data),None)
        if (not isinstance(batch,list) or data.get('next') or data.get('previous')
                or data.get('count',len(batch))!=len(batch)):
            return None
        return batch
    return data


def hydrate(c,mid,get,job=None,at=None):
    observed=(at or datetime.now(timezone.utc)).isoformat()
    sql=FIXTURE_SQL
    f=c.execute(sql,(mid,)).fetchone()
    if not f:return False
    meta=get(f"matches/{mid}/")
    data=get(f"matches/{mid}/data/") if meta else None
    data=player_list(data)
    with c:
        if not c.in_transaction:c.execute('BEGIN IMMEDIATE')
        if job is not None:job.verify(c)
        schema(c)
        # A concurrent scanner may already have committed a newer observation.
        newer=c.execute('SELECT checked_utc FROM lineup_health WHERE match_id=?',(mid,)).fetchone()
        if newer and newer[0]>observed:
            return False
        stored=store_response(c,mid,f,meta,data,observed)
        c.execute('CREATE TABLE IF NOT EXISTS lineup_checks(match_id INTEGER PRIMARY KEY,checked_utc TEXT NOT NULL)')
        c.execute("""INSERT INTO lineup_checks VALUES(?,?) ON CONFLICT(match_id)
            DO UPDATE SET checked_utc=excluded.checked_utc WHERE checked_utc<excluded.checked_utc""",(mid,observed))
        return stored


def placeholder_updates(c, mid, rows):
    """Repair only a complete bijection of team and handle, never replace real statistics."""
    incoming = {(r[6], r[1].casefold()): r for r in rows}
    if len(rows) != 22 or len(incoming) != 22:
        return False
    stored = c.execute(f"SELECT {','.join(FIELDS)} FROM player_matches WHERE match_id=?", (mid,)).fetchall()
    if len(stored) != 22:
        return False
    updates = []
    for old in stored:
        new = incoming.pop((old[6], old[1].casefold()), None)
        if new is None or old[2] not in (0, new[2]):
            return False
        if old[2] == 0:
            # Old review imports sometimes stored only a name, team and position.
            if old[3] != new[3] or any(old[4:6]) or any(old[7:13]) or any(old[16:]):
                return False
            updates.append((old,new))
    return updates


def restore_placeholder_ids(c, mid, rows, observed):
    updates = placeholder_updates(c, mid, rows)
    if not updates:
        return False
    c.execute("""CREATE TABLE IF NOT EXISTS lineup_placeholders(
        match_id INTEGER,username TEXT,original_json TEXT NOT NULL,linked_id INTEGER NOT NULL,
        observed_utc TEXT NOT NULL,PRIMARY KEY(match_id,username))""")
    assignments = ','.join(field+'=?' for field in FIELDS[2:])
    for old,new in updates:
        c.execute('INSERT INTO lineup_placeholders VALUES(?,?,?,?,?)',
                  (mid,old[1],json.dumps(dict(zip(FIELDS,old)),ensure_ascii=False),new[2],observed))
        changed = c.execute(f"""UPDATE player_matches SET {assignments}
                                WHERE match_id=? AND username=? AND vpg_user_id=0""",
                            (*new[2:],mid,old[1])).rowcount
        if changed != 1:
            raise ValueError('Placeholder changed during repair')
    return True


def normalize_team_spacing(c,mid,rows,observed):
    # A display spelling alone cannot establish membership. Require the exact UID,
    # club slug and both full elevens before touching any stored participant.
    teams = {r[6].strip() for r in rows}
    if len(teams)!=2 or len(rows)!=22:
        return False
    proposed = {r[2]:(r[6],r[7]) for r in rows}
    old = c.execute('SELECT vpg_user_id,team_name,team_slug FROM player_matches WHERE match_id=?',(mid,)).fetchall()
    if len(old)!=22 or set(proposed)!={r[0] for r in old}:
        return False
    fixes = []
    for uid,name,slug in old:
        expected,expected_slug = proposed[uid]
        if name==expected:
            continue
        if not name or name.strip()!=expected or not slug or slug!=expected_slug:
            return False
        fixes.append((mid,uid,name,expected,observed))
    if not fixes:
        return False
    c.execute("""CREATE TABLE IF NOT EXISTS lineup_team_repairs(
        match_id INTEGER, vpg_user_id INTEGER, original TEXT, replacement TEXT, observed_utc TEXT,
        PRIMARY KEY(match_id,vpg_user_id,observed_utc))""")
    c.executemany('INSERT INTO lineup_team_repairs VALUES(?,?,?,?,?)',fixes)
    c.executemany('UPDATE player_matches SET team_name=? WHERE match_id=? AND vpg_user_id=? AND team_name=?',
                  [(replacement,mid,uid,original) for mid,uid,original,replacement,_ in fixes])
    return True


def verified_side(mid,fixture,meta,data):
    """Keep a submitted XI when the other club's ID changed in VPG.

    Only an entire, positively matched side is eligible. A stray participant,
    a reused handle or two possible opponents invalidates this recovery.
    Never infer a club from the order of the rows or from the score.
    """
    if not isinstance(meta,dict) or not isinstance(data,list) or not 11<len(data)<=22:
        return []
    teams={meta.get(side+"_id"):side for side in ("home","away")}
    if len(teams)!=2 or not all(teams) or any(not isinstance(p,dict) for p in data):
        return []
    ids=Counter(p.get("team_id") for p in data)
    common=ids.keys() & teams.keys()
    if len(ids)!=2 or not all(ids) or len(common)!=1:
        return []
    cid=next(iter(common))
    side=teams[cid]
    if ids[cid]!=11 or meta.get(side+"_reported") is not True:
        return []
    if (any(str(p.get("match_id"))!=str(mid) or int(p.get("user_id") or 0)<=0 or
            not (p.get("username") or "").strip() for p in data)
            or len({int(p["user_id"]) for p in data})!=len(data)
            or len({p["username"].strip().casefold() for p in data})!=len(data)):
        return []
    status,side_rows=stage(mid,fixture,meta,[p for p in data if p["team_id"]==cid])
    return side_rows if status=="partial" and len(side_rows)==11 else []


def repair_context(c,mid,rows):
    """Correct fixture keys for the same registered account on the same side.

    Preserve independent grades and counts, and never replace a different
    recorded position silently. Called only after validating both elevens.
    """
    if len(rows)!=22:
        return
    c.executemany("""UPDATE player_matches SET
           season=:season,league_slug=:league_slug,match_date=:match_date,
           team_slug=coalesce(nullif(:team_slug,''),team_slug),opponent=:opponent,
           team_formation=coalesce(nullif(:team_formation,''),team_formation),
           position_idx=CASE WHEN :position_idx>=0 AND (position=:position OR coalesce(position,'')='')
                              THEN :position_idx ELSE position_idx END,
           position_group=CASE WHEN coalesce(position,'')='' OR position=:position
                              THEN :position_group ELSE position_group END,
           position=coalesce(nullif(position,''),:position)
           WHERE match_id=:match_id AND vpg_user_id=:vpg_user_id AND team_name=:team_name AND is_forfeit=0
           AND (season IS NOT :season OR league_slug IS NOT :league_slug OR match_date IS NOT :match_date
             OR (:team_slug<>'' AND team_slug IS NOT :team_slug) OR opponent IS NOT :opponent
             OR (:team_formation<>'' AND team_formation IS NOT :team_formation)
             OR (:position<>'' AND (coalesce(position,'')='' OR (position=:position AND
                  (position_group IS NOT :position_group OR (:position_idx>=0 AND position_idx IS NOT :position_idx))))))""",
           (dict(zip(FIELDS,r)) for r in rows if r[0]==mid))


def store_response(c,mid,f,meta,data,observed):
    if not c.in_transaction:raise ValueError('Writer transaction required')
    one_side=False
    try:
        state,rows=stage(mid,f,meta,data)
        if state=='club_conflict':
            rows=verified_side(mid,f,meta,data)
            if rows:
                one_side=True
                state='partial'
    except (ValueError,TypeError,AttributeError,OverflowError):
        state,rows='invalid_data',[]
    home,away=f[3:5]
    counts=Counter(r[6] for r in rows)
    detail='no change'
    schema(c)
    # Recheck the revision under the writer lock after both network calls.
    c.execute('INSERT OR REPLACE INTO lineup_health VALUES(?,?,?,?,?,?)',
        (mid,state,counts[home],counts[away],observed,detail))
    current=c.execute(FIXTURE_SQL,(mid,)).fetchone()
    if not current or tuple(current)!=tuple(f):
        c.execute("UPDATE lineup_health SET state='revision_conflict' WHERE match_id=?",(mid,))
        return False
    record_revision(c,mid,meta,data,'club_conflict' if one_side else state,observed)
    if state=='administrative':
        c.execute('UPDATE fixtures SET is_forfeit=1 WHERE match_id=?',(mid,))
        c.execute("""UPDATE vod_processing_queue SET status='SKIPPED_DEFAULT',stage_msg='VPG administrative result'
                 WHERE match_id=? AND status IN ('QUEUED','WAITING_VOD','PROCESSING')""",(mid,))
    if not rows:return False
    old=c.execute('SELECT vpg_user_id,team_name,username FROM player_matches WHERE match_id=?',(mid,)).fetchall()
    repaired = (state=='complete' and len(old)==22 and any(r[0]==0 for r in old)
                and restore_placeholder_ids(c,mid,rows,observed))
    spaced = (state=='complete' and len(old)==22 and any(t and t.strip()!=t for _,t,_ in old)
              and normalize_team_spacing(c,mid,rows,observed))
    if repaired or spaced:
        old=c.execute('SELECT vpg_user_id,team_name,username FROM player_matches WHERE match_id=?',(mid,)).fetchall()
    if old:
        existing={(uid,t) for uid,t,_ in old}
        proposed={(r[2],r[6]) for r in rows}
        if state=='partial' and len(rows)<=len(old):
            c.execute("UPDATE lineup_health SET detail='existing revision retained' WHERE match_id=?",(mid,))
            return False
        if len(existing)!=len(old) or not existing.issubset(proposed):
            c.execute("""UPDATE lineup_health SET state='identity_conflict',
                       detail='existing participants conflict with response' WHERE match_id=?""",(mid,))
            return False
    # The repair path adds missing participants only. Keep the original statistics
    # and avoid reassigning an existing handle to a different participant.
    if old:
        used={u.casefold() for _,_,u in old}
        known={uid for uid,_,_ in old}
        # A score correction must also reach prior player rows, even if IDs are unchanged.
        outcomes=[(r[10],r[11],r[12],mid,r[2],r[10],r[11],r[12]) for r in rows if r[2] in known]
        missing=[r for r in rows if r[2] not in known]
        if any(r[1].casefold() in used for r in missing):
            c.execute("UPDATE lineup_health SET state='identity_conflict' WHERE match_id=?",(mid,))
            return False
        if state=='complete':
            repair_context(c,mid,rows)
        rows=missing
        c.executemany("""UPDATE player_matches SET team_gf=?,team_ga=?,team_result=?
                         WHERE match_id=? AND vpg_user_id=? AND
                         (team_gf IS NOT ? OR team_ga IS NOT ? OR team_result IS NOT ?)""",outcomes)
    c.executemany(f"INSERT INTO player_matches ({','.join(FIELDS)}) VALUES ({','.join('?' for _ in FIELDS)})",rows)
    hs,aws=meta.get('home_slug') or f[5],meta.get('away_slug') or f[6]
    c.execute("""UPDATE fixtures SET home_slug=?,away_slug=?,home_formation=?,away_formation=?,
                 data_synced=? WHERE match_id=?""",(hs,aws,meta.get('home_formation') or '',
                 meta.get('away_formation') or '',int(state=='complete'),mid))
    c.execute("UPDATE vod_processing_queue SET home_slug=?,away_slug=? WHERE match_id=?",(hs,aws,mid))
    c.execute("UPDATE lineup_health SET detail=? WHERE match_id=?",('verified side only' if one_side else
              'placeholders repaired' if repaired else 'team spacing repaired' if spaced else 'stored',mid))
    return state=='complete'
