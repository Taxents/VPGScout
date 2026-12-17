"""Small cache of public gaming handles only, bound to verified VPG user IDs."""
import re
import time
from urllib.parse import quote

FIELDS=('xbox','psn','origin')


def install(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS vod_gaming_handles(
        vpg_user_id INTEGER PRIMARY KEY, username TEXT NOT NULL,
        xbox TEXT, psn TEXT, origin TEXT, checked_utc TEXT NOT NULL)""")


def clean(value):
    if not isinstance(value,str):return None
    text=value.strip()
    if not re.fullmatch(r'[\w .#\-]{3,40}',text) or text.isdigit():return None
    if text.casefold() in ('unknown','none','null','false','true','unlinked','not set','n/a','undefined'):
        return None
    return text


def cache_profile(conn,uid,name,profile):
    if (not isinstance(profile,dict) or not isinstance(uid,int) or uid<=0
            or str(profile.get('id'))!=str(uid) or not isinstance(profile.get('username'),str)
            or profile['username'].strip().casefold()!=name.strip().casefold()):
        return None
    fields={k:clean(profile.get(k)) for k in FIELDS}
    conn.execute("""INSERT OR REPLACE INTO vod_gaming_handles
        (vpg_user_id,username,xbox,psn,origin,checked_utc) VALUES (?,?,?,?,?,datetime('now'))""",
        (uid,name,*(fields[k] for k in FIELDS)))
    return {k:v for k,v in fields.items() if v}


def lookup(conn,players,get,progress=None,budget_s=12.):
    """Call only for visible formation cards. No transaction spans a network request."""
    if conn.in_transaction:raise RuntimeError('Profile lookup inside transaction')
    start=time.monotonic()
    handles={}
    failed=0
    requests=0
    for p in players:
        uid,name=p['uid'],p['name']
        if not isinstance(uid,int) or uid<=0 or not name:continue
        row=conn.execute("""SELECT xbox,psn,origin FROM vod_gaming_handles
            WHERE vpg_user_id=? AND username=? AND checked_utc>datetime('now','-7 days')""",
            (uid,name)).fetchone()
        if row is not None:
            handles[uid]={k:v for k,v in zip(FIELDS,row) if v}
            continue
        if failed>=2 or requests>=22 or time.monotonic()-start>=budget_s:continue
        if progress:progress()
        if requests:time.sleep(.15)
        requests+=1
        profile=get('users/'+quote(name,safe='')+'/',timeout=3)
        if profile is None:
            failed+=1
            continue
        with conn:
            fields=cache_profile(conn,uid,name,profile)
        if fields is not None:handles[uid]=fields
    return handles

