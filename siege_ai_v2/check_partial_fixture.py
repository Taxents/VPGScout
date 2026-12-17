"""Evaluate the one-lineup queue case using public VOD data in a disposable frame store."""
from contextlib import closing
import time
import cv2
import torch

from .baseline import LAB,DB,read,save
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
from . import lobby
from .coverage import inspect_broadcast


def run(compare=False):
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(3)
    mid=1656073
    with closing(read()) as conn:
        job=conn.execute('SELECT * FROM vod_processing_queue WHERE match_id=?',(mid,)).fetchone()
        clubs=[job['home_team'],job['away_team']]
        tags=tuple(conn.execute('SELECT team_abbr FROM clubs WHERE team_name=?',(club,)).fetchone()[0] for club in clubs)
        players=lobby.roster(conn,mid,clubs)
    assert job['vod_id']=='2955082351' and job['seek_offset_s']==42 and job['score_str']=='1-2'
    assert len(players)==11 and all(p['side']==1 for p in players)
    start=time.perf_counter()
    def report(stage,pct,msg):
        guard()
        if stage!='STREAM_HLS' or '00/' in msg and '000/' in msg:
            print(stage,pct,msg,flush=True)
    url,_=resolve_twitch_hls_url(job['vod_id'])
    cards=lobby.probe(url,42,players,guard)
    print('Lobby',len(cards['slots']) if cards else 0,flush=True)
    stream=stream_hls_slice_to_memory(url,42,1060,6,extract_audio=False,progress_cb=report,track_symbols=True)
    frames=stream['frames']
    try:
        ing,cov=inspect_broadcast(frames,6,job['vod_url'],*clubs,tags,lambda *a:guard())
        evidence={k:v for k,v in cov.items() if k!='clock_timeline'}
        result=dict(fixture=mid,clubs=clubs,tags=tags,roster=[0,len(players)],source=job['vod_url'],
                    offset=42,frames=len(frames),lobby_slots=len(cards['slots']) if cards else 0,
                    coverage=evidence,decode_and_check_s=round(time.perf_counter()-start,2))
        if not compare:save(LAB/'partial-fixture.json',result)
        print(result,flush=True)
        from .camera_screen import screen
        from .broadcast_candidate import support
        import json
        with closing(read()) as conn:
            proof=support(conn,mid,clubs,job['vod_url'],42,job['score_str'],cov)
        assert proof and not cov['verified']
        folder=LAB/('compressed-1656073' if compare else 'anonymous-1656073')
        trial=None
        if compare:
            from .camera_comparison import Comparison
            trial=Comparison(LAB/'radar-fade.pt')
        info=screen(frames,(),6,mid,clubs,tags,job['score_str'],[],'auto',folder,
                    42,job['vod_url'],progress=report,prepared=(ing,cov),anonymous_db=DB,comparison=trial)
        ledger=json.loads((folder/'lineup-control.json').read_text())
        contacts=json.loads((folder/'lineup-contacts.json').read_text())
        assert not contacts['players'] and not ledger['track_key']
        assert all(not s.get('marker') for s in ledger['spans'])
        result.update(proof=proof,screen=info,wall_s=round(time.perf_counter()-start,2),
                      spells=len(ledger['spans']),changes=len(ledger['events']),totals=ledger['totals'])
        if compare:
            from .check_anonymous_projection import dropout,agreement
            data=trial.result
            a=data['positions']
            ok=data['accepted']
            assert not data['slanted']
            stop=data['perspective']['stop']
            result['comparison']=dict(positions=sum(map(len,a)),frames=sum(map(bool,a)),fit=data['perspective'],
                clear=agreement(a,trial.rows,ok,stop,10),blank=sum(map(len,a[2160:2178])),
                dropout=dropout(a,trial.rows,ok,set(data['cuts']),stop))
            print(result['comparison'],flush=True)
            save(folder/'camera-projections.json',data)
            save(folder/'comparison.json',result)
        else:save(LAB/'anonymous-check.json',result)
        print(result['wall_s'],result['spells'],result['changes'],result['totals'])
    finally:
        frames.close()


if __name__=='__main__':
    import sys
    run('--compare' in sys.argv)
