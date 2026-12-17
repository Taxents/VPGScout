"""Persist one reviewed scoreboard window. Only exact match and source pairs can reuse it."""
import json,re,sqlite3,sys
from pathlib import Path
from .baseline import DB,LAB,now,save
from .auto_queue import ensure_auto_queue_schema
from .windows import evaluate

def bind(c,source,aliases,apply=False):
    if not re.fullmatch('[0-9]+',source['vod']):raise ValueError('invalid VOD')
    if not all(re.fullmatch('[A-Z0-9]{2,4}',s) for s in aliases) or len(aliases)!=2:
        raise ValueError('two reviewed scoreboard tags required')
    mid=source['mid']
    fixture=dict(c.execute("select * from fixtures where match_id=?",(mid,)).fetchone())
    if fixture['status']!='complete' or fixture['is_forfeit']:raise ValueError('fixture unavailable')
    windows=evaluate(source['anchors'],fixture,aliases,source['step'])
    matches=[w for w in windows if not w['missing'] and list(aliases)==list(w['tags'])]
    if len(matches)!=1:raise ValueError(f'No unique full match for supplied tags and final score: {windows}')
    w=matches[0]
    channel=source.get('channel')
    if channel is not None and not re.fullmatch('[a-zA-Z0-9_]{3,25}',channel):
        raise ValueError('invalid channel')
    revision={k:fixture[k] for k in ('league_slug','home_team','away_team','kickoff_utc','home_score','away_score')}
    evidence=dict(window=w,source_utc=source['utc'],reviewed_utc=now(),vod=source['vod'],mid=mid,revision=revision)
    if apply:
        ensure_auto_queue_schema(c)
        with c:
            c.execute('BEGIN IMMEDIATE')
            current=c.execute("SELECT * FROM fixtures WHERE match_id=?",(mid,)).fetchone()
            if not current or dict(current)!=fixture:
                raise ValueError('fixture changed during review')
            prior=c.execute("SELECT * FROM vod_processing_queue WHERE match_id=?",(mid,)).fetchone()
            if not prior or prior['status'] not in ('REVIEW','QUEUED','WAITING_VOD','NO_VOD','FAILED'):
                raise ValueError('job is active, completed, or intentionally excluded')
            if prior['vod_id'] and prior['vod_id']!=source['vod']:raise ValueError('source changed')
            if prior['score_str']!=w['score'] or any(prior[k]!=revision[k] for k in
                    ('league_slug','home_team','away_team','kickoff_utc')):
                raise ValueError('queue revision differs from fixture')
            if channel and prior['vod_id'] and prior['twitch_channel'] and channel.lower()!=prior['twitch_channel'].lower():
                raise ValueError('source channel changed')
            if c.execute("""select 1 from match_windows where vod_id=? and match_id!=?
                    and start_s<? and end_s>?""",(source['vod'],mid,w['end'],w['start'])).fetchone():
                raise ValueError('overlap with another fixture')
            c.execute("""insert or replace into match_windows
                (match_id,vod_id,start_s,end_s,home_tag,away_tag,score,evidence)
                values(?,?,?,?,?,?,?,?)""",(mid,source['vod'],w['start'],w['end'],*aliases,w['score'],json.dumps(evidence)))
            c.execute("""update vod_processing_queue set status='QUEUED',attempts=0,next_retry_utc='',
                vod_id=?,vod_url=?,twitch_channel=?,seek_offset_s=?,progress_pct=0,
                stage_msg='Reviewed scoreboard window, ready to re-analyze',
                updated_utc=?,error_msg='' where match_id=?""",(source['vod'],'https://www.twitch.tv/videos/'+source['vod'],
                channel or (prior['twitch_channel'] if prior['vod_id'] else '') or '',max(0,w['start']-20),now(),mid))
    return evidence

if __name__=='__main__':
    source=json.loads(Path(sys.argv[1]).read_text(encoding='utf8'))
    tags=tuple(sys.argv[2:4])
    apply='--apply' in sys.argv
    c=sqlite3.connect(DB.as_uri()+('?mode=rw' if apply else '?mode=ro'),uri=True)
    c.row_factory=sqlite3.Row
    result=bind(c,source,tags,apply)
    c.close()
    print(result)
    if apply:save(LAB/f"binding-{source['mid']}.json",result)
