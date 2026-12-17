"""Production full-depth worker test on one public source and a private copy of the queue."""
from contextlib import closing
from pathlib import Path
import tempfile,sqlite3,time,threading,json
from .baseline import LAB,read,save
from .auto_queue import process_next_queued_match,ensure_auto_queue_schema
from .gpu_bench import guard


def monitor(db,stop):
    with closing(sqlite3.connect(db)) as c:
        while not stop.wait(15):
            print(c.execute("select progress_pct,stage_msg from vod_processing_queue where match_id=1658021").fetchone(),flush=True)


def check(sequence=False,radar=False,resume=False,paired=False,*,colour=False):
    from unittest.mock import patch
    from .camera_resume import Chunks,CHUNK
    from contextlib import nullcontext
    if resume and not radar:raise ValueError('Resume test requires --radar')
    import torch,cv2
    guard()
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    name='radar-resume' if resume else 'radar-worker' if radar else 'sequence-worker' if sequence else 'live-worker'
    if paired:name='icon-worker'
    if colour:
        from datetime import datetime,timezone
        name='colour-peak-worker-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        print(name,flush=True)
    root=LAB/name
    mid=1658021
    with tempfile.TemporaryDirectory() as tmp:
        db=Path(tmp)/'copy.sqlite'
        with closing(read()) as src,closing(sqlite3.connect(db)) as c:
            src.backup(c)
            ensure_auto_queue_schema(c)
            row=c.execute("""SELECT q.vod_id,w.start_s,w.end_s,w.home_tag,w.away_tag,q.score_str
                FROM vod_processing_queue q JOIN match_windows w USING(match_id,vod_id)
                WHERE match_id=?""",(mid,)).fetchone()
            if row!=('2954983023',4990,5862,'ATL','SG','0-1'):raise ValueError('Different source binding')
            c.execute("UPDATE vod_processing_queue SET status='SKIPPED_USER' WHERE match_id!=?",(mid,))
            c.execute("UPDATE vod_processing_queue SET priority=55,status='QUEUED',next_retry_utc='' WHERE match_id=?",(mid,))
            c.execute("UPDATE league_tracking_settings SET keep_vod_frames=0")
            c.commit()
            stop=threading.Event()
            observer=threading.Thread(target=monitor,args=(db,stop),daemon=True)
            observer.start()
            start=time.perf_counter()
            try:
                if resume:
                    original=Chunks.save
                    def interrupt(cache,*args):
                        original(cache,*args)
                        if cache.metrics['saved']==2*CHUNK:raise InterruptedError('Test pause')
                    with patch.object(Chunks,'save',interrupt):
                        paused=process_next_queued_match(db,root)
                    if (paused['status']!='CANCELLED' or c.execute('SELECT count(*) FROM vod_job_leases').fetchone()[0]
                        or c.execute('SELECT count(*) FROM vod_camera_chunks WHERE match_id=?',(mid,)).fetchone()[0]!=2):
                        raise ValueError(f'Pause failed {paused}')
                    print('Verified two saved chunks and no active lease',flush=True)
                    start=time.perf_counter()
                with nullcontext() if radar else patch('siege_ai_v2.radar_route.eligible',return_value=False):
                    result=process_next_queued_match(db,root)
            finally:
                stop.set()
                observer.join()
            wall=time.perf_counter()-start
            print(result,flush=True)
            if result.get('status') not in ('REVIEW','DONE') or result['match_id']!=mid:raise ValueError('No result')
            run_id=result['run_id']
            folder=root/run_id
            run=json.loads((folder/'match_analysis.json').read_text(encoding='utf8'))
            state=c.execute('SELECT status,run_id,progress_pct FROM vod_processing_queue WHERE match_id=?',(mid,)).fetchone()
            if state!=(result['status'],run_id,100):raise ValueError('Queue state mismatch')
            if c.execute('SELECT count(*) FROM vod_job_leases').fetchone()[0]:raise ValueError('Leaked lease')
            if c.execute('SELECT count(*) FROM vod_runs_meta WHERE run_id=? AND match_id=?',(run_id,mid)).fetchone()[0]!=1:
                raise ValueError('Missing revision')
            cov=run['coverage']
            chunks=cov.get('camera_checkpoints',{})
            if chunks.get('restored')!=(2*CHUNK if resume else 0) or chunks.get('saved',0)+chunks.get('restored',0)!=5400 or c.execute('SELECT count(*) FROM vod_camera_chunks WHERE match_id=?',(mid,)).fetchone()[0]:
                raise ValueError('Camera cache lifecycle failed')
            if not (cov.get('pass_camera_check') and cov.get('clock_bins')==9 and cov['last_score']=='0-1'):
                raise ValueError('Coverage or contact checks failed')
            counts={table:c.execute(f'SELECT count(*) FROM {table} WHERE run_id=?',(run_id,)).fetchone()[0]
                    for table in ('vod_player_stats','vod_club_motifs')}
            if not cov['verified'] and any(counts.values()):raise ValueError('Review leaked into profile')
            if not (folder/'lineup.html').is_file() or (folder/'frames').exists():raise ValueError('Media retention')
            timeline=json.loads((folder/'lineup-players.json').read_text(encoding='utf8'))
            if (timeline['match_id']!=mid or timeline['vod']!=row[0] or timeline['status']!='review only'
                or not timeline['players'] or len(timeline['players'])!=cov['lineup_tracking']['review_players']):
                raise ValueError('Missing or inconsistent provisional player evidence')
            summary=dict(status=result['status'],wall_s=wall,reserved_mib=torch.cuda.max_memory_reserved()//2**20,
                run_id=run_id,match_id=mid,source=row[0],offset=run['source']['offset_s'],bench=run['v2_benchmarks'],
                outputs=counts,coverage={k:v for k,v in cov.items() if k not in ('clock_timeline','lineup','unresolved')})
            if radar and ('radar_world' not in cov or result['status']!='REVIEW' or not run.get('candidate_tracks')):
                raise ValueError('Expected radar review '+str(cov.get('radar_trial')))
            if sequence or radar:
                control=json.loads((folder/'lineup-control.json').read_text(encoding='utf8'))
                if ('sequence_totals' not in control or control['status']!='review only'
                        or timeline['track_key']!=control['track_key'] or len(timeline['players'])!=11):
                    raise ValueError('Missing sequence evidence')
            if paired:
                import zlib
                layer=json.loads((folder/'playback.json').read_text())
                assert layer['spans'] and layer['source_crc']==zlib.crc32((folder/'match_analysis.json').read_bytes())
                assert not (folder/'paired-radar.npz').exists()
                report=json.JSONDecoder().raw_decode((folder/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
                assert report['motion']['analysis_eligible'] is False
                assert report['motion']['camera_windows']>0
                assert report['motion']['second_reader_windows']>0
                assert report['motion']['replacements']
                if colour:
                    summary['colour_peak_windows']=report['motion']['colour_peak_windows']
                    assert any(s['method']=='colour peaks' and s['left']==709 and s['right']==732 and s['key'][0]==6
                               for s in report['motion']['spans'])
                assert report['motion']['joint_windows']>0
                summary['joint_windows']=report['motion']['joint_windows']
                # The scoreboard fade at 3030 used to truncate this path.
                # Check the anchored coordinates and the new far endpoint.
                assert [3030,3033] in cov['scoreboard_fades']
                assert any(j['start']==2967 and j['first'] is not None and j['last'] is not None
                           and len(j['points'])>=68 and len(j['agreement'])>=8
                           and j['points'][0]==[55.747,20.528] for j in layer['joint'])
                summary['native_joint_candidates']=len(layer['joint'])
                summary['colour_windows']=report['motion'].get('colour_windows',0)
                assert summary['colour_windows']>0
                summary.update(corrections=len(report['motion']['replacements']),
                               second_reader_windows=report['motion']['second_reader_windows'],
                               witness_links=report['motion']['witness_links'])
                assert report['motion']['paired_ball_samples']>0
                summary.update(withheld_ball_flashes=len(report['motion']['withheld_ball_flashes']),
                               paired_ball_samples=report['motion']['paired_ball_samples'],
                               paired_ball_conflicts=report['motion']['paired_ball_conflicts'])
                links=sum('end_id' in span for span in layer['spans'])
                assert links>0
                summary.update(paired_windows=report['motion']['paired_windows'],native_windows=len(layer['spans']),
                               camera_windows=report['motion']['camera_windows'],cross_id=links)
                print('Paired windows',summary['paired_windows'],summary['native_windows'],flush=True)
            save(LAB/(name+'.json'),summary)
            print(wall,counts,cov['checks'],cov.get('lineup_tracking'))


if __name__=='__main__':
    import sys
    check('--sequence' in sys.argv,'--radar' in sys.argv,'--resume' in sys.argv,'--paired' in sys.argv,colour='--colour' in sys.argv)
