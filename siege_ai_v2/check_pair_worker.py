"""Private queue rehearsal with public VPG sources, no forced window or aliases."""
import sqlite3,tempfile,time,threading,json,zlib
from contextlib import closing
from pathlib import Path
from .baseline import read,LAB,save
from .auto_queue import ensure_auto_queue_schema,process_next_queued_match
from .gpu_bench import guard

MID=1664581
ROOT=LAB/'star-integrated'


def monitor(path,stop):
    with closing(sqlite3.connect(path)) as c:
        while not stop.wait(10):
            print(c.execute('SELECT progress_pct,stage_msg,vod_id,seek_offset_s FROM vod_processing_queue WHERE match_id=?',(MID,)).fetchone(),flush=True)


def validate_selected(folder,run):
    page=(folder/'lineup.html').read_text(encoding='utf8')
    data=json.JSONDecoder().raw_decode(page.split('const data=')[1])[0]
    selected=data['solo']['selected']
    assert data['match_id']==MID and data['vod']==run['coverage']['opposing_view']['primary']
    assert selected['uid']==377647 and selected['role']=='RCM' and selected['number']==6
    assert not selected['analysis_eligible'] and not data['players'] and data['tracking'] is None
    samples=selected['sightings']
    assert len(samples)==run['coverage']['lineup_tracking']['selected_samples']
    assert samples[0]['i']<2700 and samples[-1]['i']>3250
    assert all(any(p[2]==s['key'] and p[3] for p in data['solo']['frames'][s['i']][0]) for s in samples)
    return selected


def check(root=ROOT):
    import torch,cv2
    guard()
    torch.set_num_threads(4)
    cv2.setNumThreads(2)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'copy.sqlite'
        with closing(read()) as src,closing(sqlite3.connect(path)) as c:
            src.backup(c)
            ensure_auto_queue_schema(c)
            c.execute("UPDATE vod_processing_queue SET status='SKIPPED_USER' WHERE match_id!=?",(MID,))
            c.execute("UPDATE vod_processing_queue SET priority=55,status='QUEUED',next_retry_utc='',attempts=0 WHERE match_id=?",(MID,))
            c.execute("UPDATE league_tracking_settings SET keep_vod_frames=0")
            assert not c.execute('SELECT 1 FROM match_windows WHERE match_id=?',(MID,)).fetchone()
            c.commit()
            stop=threading.Event()
            observer=threading.Thread(target=monitor,args=(path,stop),daemon=True)
            observer.start()
            start=time.perf_counter()
            try:result=process_next_queued_match(path,root)
            finally:stop.set();observer.join()
            print(result,flush=True)
            elapsed=time.perf_counter()-start
            assert result['status']=='REVIEW' and result['match_id']==MID
            rid=result['run_id']
            folder=root/rid
            run=json.loads((folder/'match_analysis.json').read_text(encoding='utf8'))
            pair=run['coverage'].get('opposing_view')
            print('comparison',str(pair)[:230],flush=True)
            assert pair and pair['status']=='aligned' and not pair['analysis_eligible']
            page=(folder/'pair-review.html').read_bytes()
            assert zlib.crc32(page)==pair['crc32'] and not (folder/'frames').exists()
            assert pair['match_id']==MID and len(pair['passages'])==2
            data=json.JSONDecoder().raw_decode(page.decode('utf8').split('const data=')[1])[0]
            assert [sum(bool(s['name']) for s in r['slots']) for r in data['lobbies']]==pair['exact']
            assert not run['coverage']['verified'] and run['coverage']['broadcast_candidate']['publication'] is False
            assert not any(k in page for k in (b'hls_url',b'usher.ttvnw.net',b'token='))
            assert {pair['primary'],pair['alternate']}=={'2953157619','2953135352'}
            assert c.execute('SELECT status,run_id,vod_id FROM vod_processing_queue WHERE match_id=?',(MID,)).fetchone()==('REVIEW',rid,pair['primary'])
            assert c.execute('SELECT count(*) FROM vod_runs_meta WHERE match_id=?',(MID,)).fetchone()[0]==1
            assert not c.execute('SELECT 1 FROM vod_job_leases').fetchone()
            for table in ('vod_player_stats','vod_club_motifs'):
                assert not c.execute(f'SELECT 1 FROM {table} WHERE run_id=?',(rid,)).fetchone()
            radar=run['coverage']['lineup_tracking']['anonymous_radar']
            selected=validate_selected(folder,run)
            print('selected',len(selected['sightings']),flush=True)
            assert not radar['analysis_eligible'] and radar['median']>=15
            assert all(p['shape_controls'] for p in pair['passages'])
            save(root.with_suffix('.json'),dict(result=result,wall_s=round(elapsed,2),
                 reserved_mib=torch.cuda.max_memory_reserved()//2**20,comparison=pair,radar=radar,profile_writes=0))


if __name__=='__main__':check()

