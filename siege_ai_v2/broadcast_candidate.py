"""Corroborate an anonymous review when club tags differ from VPG abbreviations."""
from datetime import datetime
import json
import re
import sqlite3


def compact(text):
    return re.sub('[^a-z0-9]', '', text.lower())


def tag(name):
    words = re.findall('[A-Z0-9]+',name.upper())
    if not words:
        return ''
    return re.sub('[AEIOU]', '', words[0])[:3]


def support(conn, mid, clubs, url, start, score, cov):
    """Review only. Never extend the verified alias dictionary or match window."""
    if cov.get('verified') or not cov.get('clock_complete') or cov.get('clock_reset',True):
        return
    pair = [tag(club) for club in clubs]
    if (len(set(pair))!=2 or any(len(t)!=3 for t in pair) or pair!=cov.get('scoreboard')
            or not score or score!=cov.get('last_score') or cov.get('clock_bins')!=9
            or cov.get('scoreboard_votes',0)<max(30,.90*cov.get('clock_samples',0))
            or cov.get('kit_swatches',{}).get('status')!='stable'):
        return
    try:
        job = conn.execute("""SELECT q.vod_id,q.twitch_channel,q.seek_offset_s,q.kickoff_utc,
            f.home_team,f.away_team,f.home_score,f.away_score,v.payload
            FROM vod_processing_queue q JOIN fixtures f USING(match_id)
            JOIN vod_catalogue v ON v.login=q.twitch_channel
            WHERE q.match_id=? AND q.vod_url=? AND q.score_str=? AND f.status='complete'
            AND f.is_forfeit=0 AND f.kickoff_utc=q.kickoff_utc""",(mid,url,score)).fetchone()
        if not job:
            return
        vid,channel,offset,kickoff,h,a,hg,ag,payload = job
        if (list(clubs)!=[h,a] or f'{hg}-{ag}'!=score or start!=offset or start<0
                or not re.fullmatch('[0-9]+',vid) or url!='https://www.twitch.tv/videos/'+vid):
            return
        vod, = [v for v in json.loads(payload) if str(v.get('id'))==vid]
        owner, = [i for i,name in enumerate(clubs) if compact(name)==channel.lower() and len(compact(name))>=6]
        opponent = compact(clubs[1-owner])
        title = re.split(r'\b(?:vs?\.?|versus)\s+',vod['title'],flags=re.I)
        if len(title)!=2 or len(opponent)<6 or compact(title[-1])!=opponent:
            return
        delta = (datetime.fromisoformat(kickoff)-datetime.fromisoformat(vod['createdAt'])).total_seconds()-start
        if abs(delta)>600 or not 480<=vod['lengthSeconds']-start<=1800:
            return
        alternatives = conn.execute("""SELECT match_id FROM fixtures WHERE
            home_team=? AND away_team=? AND is_forfeit=0
            AND abs(julianday(kickoff_utc)-julianday(?))<=1./24""",(h,a,kickoff)).fetchall()
        if len(alternatives)!=1 or alternatives[0][0]!=mid:
            return
        return dict(scope='anonymous camera review',fixture=mid,clubs=list(clubs),vod=vid,offset=start,
                    tags=pair,score=score,channel=channel,owner=owner,kickoff_delta_s=round(delta,1),
                    reason='Club channel, exact opponent title, clock, score and ordered consonant tags',
                    publication=False)
    except (sqlite3.Error,ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return

