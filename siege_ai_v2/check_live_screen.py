"""Production queue dispatch on a copy. No changes to the live database or source media."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3,tempfile,time
from .baseline import LAB,read,save
from .auto_queue import process_next_queued_match,ensure_auto_queue_schema
from .gpu_bench import guard


def verify(trial=False,identity=False,cues=False):
    mid=1658021
    guard()
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/'copy.sqlite'
        with closing(read()) as src,closing(sqlite3.connect(db)) as dest:
            src.backup(dest)
            ensure_auto_queue_schema(dest)
            row=dest.execute("""SELECT q.vod_id, w.start_s,w.end_s,w.home_tag,w.away_tag,q.score_str
                FROM vod_processing_queue q JOIN match_windows w USING(match_id,vod_id)
                WHERE match_id=?""",(mid,)).fetchone()
            if row!=('2954983023',4990,5862,'ATL','SG','0-1'):raise ValueError('Different source binding')
            dest.execute("UPDATE vod_processing_queue SET status='SKIPPED_USER' WHERE match_id!=?",(mid,))
            dest.execute("UPDATE vod_processing_queue SET status='QUEUED',next_retry_utc='' WHERE match_id=?",(mid,))
            dest.execute("DELETE FROM vod_screens WHERE match_id=?",(mid,))
            dest.commit()
            def counts():
                return [dest.execute('select count(*) from '+t).fetchone()[0] for t in
                        ('vod_player_stats','vod_club_motifs','vod_runs_meta')]
            before=counts()
            started=time.perf_counter()
            result=process_next_queued_match(db,LAB,screen_only=True)
            wall=time.perf_counter()-started
            print(result,flush=True)
            if result['status']!='SCREENED':raise RuntimeError('Screen failed')
            if process_next_queued_match(db,LAB,screen_only=True)['status']!='IDLE':raise ValueError('Duplicate scan')
            folder=Path(result['folder'])
            info=result['report']
            if before!=counts():raise ValueError('Unexpected publication')
            if dest.execute('select count(*) from vod_job_leases').fetchone()[0]:raise ValueError('Leaked lease')
            state=dest.execute('select status from vod_processing_queue where match_id=?',(mid,)).fetchone()[0]
            if state!='QUEUED':raise ValueError('Lost full analysis job')
            detail=json.loads((folder/'camera-control.json').read_text(encoding='utf8'))
            if detail['offset']!=4970 or len(detail['ball'])!=info['frames']:raise ValueError('Timing mismatch')
            if not all(abs(e['vod_s']-4970-e['timestamp_s'])<.002 for e in detail['changes']):
                raise ValueError('Offset error')
            if '2954983023' not in (folder/'lineup.html').read_text(encoding='utf8'):raise ValueError('No source')
            ledger=json.loads((folder/'lineup-players.json').read_text(encoding='utf8'))
            if (ledger['match_id']!=mid or ledger['vod']!=row[0] or ledger['status']!='review only'
                or not ledger['players'] or len(ledger['players'])!=info['lineup']['review_players']):
                raise ValueError('Missing or inconsistent provisional player evidence')
            name='identity-screen.json' if identity else ('guarded-screen.json' if trial else 'live-screen.json')
            if cues:name='cues-screen.json'
            save(LAB/name,dict(info,wall_s=wall,fixture=mid,source=row[0],start=4970,
                folder=folder.relative_to(LAB).as_posix(),queue=state,duplicate='IDLE',published=False))
            from .replay_markers import replay
            if not trial and not identity:replay()
            print('Seconds',wall,flush=True)


if __name__=='__main__':
    import sys
    if '--cues' in sys.argv:verify(identity=True,cues=True)
    elif '--identity' in sys.argv:verify(identity=True)
    elif '--trial' in sys.argv:
        from . import camera_stream
        camera_stream.RECHECK=True
        verify(True)
    else:verify()
