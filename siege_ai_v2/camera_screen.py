"""Bounded local first pass. Requires a checked fixture and consistent kit evidence.
No world-coordinate inference, tactical publication, live database or external model calls.
"""
from pathlib import Path
import cv2,numpy as np,torch,time
from .baseline import LAB,digest,save
from .ball_data import read
from .batching import camera_batches,CameraInference
from .camera_stream import CameraStream
from .classic_radar import Scanner
from .coverage import FrameStore,inspect_broadcast
from .fast_players import StudentDetector,MODEL
from .gpu_bench import guard,decode_halves
from .lineup_report import write_report
from .pilot_compare import reviewed_changes
from .stage3_tracker import DinoV2ReIDExtractor,UnsupervisedKitClassifier
from .kit_evidence import assignment


def validate_fixture(coverage,expected,roster,home_lighter):
    if type(home_lighter) is not bool and home_lighter!='auto':
        raise ValueError('Check kit orientation before team attribution')
    if not expected or not coverage.get('verified') or coverage.get('last_score')!=expected:
        raise ValueError('Unverified teams, clock or final score')
    if (len(roster)!=22 or len({p['uid'] for p in roster})!=22
            or any(not p['uid'] for p in roster) or
            any(sum(p['side']==side for p in roster)!=11 for side in (0,1))):
        raise ValueError('Requires complete, distinct fixture participants')


def screen(store,periods,fps,match_id,clubs,tags,score,roster,home_lighter,folder,
           start=0,url='',lobby=None,symbols=None,progress=None,prepared=None,capture=None,cache=None,anonymous_db=None,comparison=None):
    def check(pct,msg):
        if progress:progress('SCREEN',pct,msg)
        guard()
    check(15,'Checking scoreboard and team colours')
    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0]<4*1024**3:
        raise RuntimeError('GPU busy')
    started=time.perf_counter()
    ing,cov=prepared or inspect_broadcast(store,fps,url,*clubs,tags,lambda _,pct,msg:check(pct,msg))
    candidate=None
    if anonymous_db is None:
        validate_fixture(cov,score,roster,home_lighter)
    else:
        from .broadcast_candidate import support
        from .baseline import read as connect_readonly
        from contextlib import closing
        with closing(connect_readonly(anonymous_db)) as conn:
            candidate=support(conn,match_id,clubs,url,start,score,cov)
        if not candidate or roster or lobby or home_lighter!='auto' or capture is not None:
            raise ValueError('Unbound anonymous review')
        symbols={'rows':[]}
    read_s=time.perf_counter()-started
    live=ing.live_frame_mask
    boundaries=set(ing.cut_frames)|set(periods)
    from .radar_resets import relocations
    resets=relocations(symbols,live,boundaries,fps)
    for reset in resets:
        boundaries.update((reset['first'],reset['return_frame']))
    detector=StudentDetector()
    infer=CameraInference(detector,8)
    camera=CameraStream('cuda')
    scanner=Scanner(fps) if symbols is None else None
    kit=UnsupervisedKitClassifier()
    boxes,labs=[],[]
    # The frame store is read by one producer. Each consumer batch is released
    # after extracting the compact positions, colours and contact evidence.
    from .camera_resume import CHUNK
    restored=None
    empty_balls=[[] for _ in live]
    if comparison is not None:comparison.prepare(store,live)
    for indices,batch in camera_batches(store,[True]*len(store),8,True):
        if indices.start%120==0:
            check(18+int(indices.start*75/len(store)),f'Checking players and ball {indices.start}/{len(store)}')
        mask=live[indices.start:indices.stop]
        packed=[]
        for frame_index,(frame,ok) in enumerate(zip(batch,mask,strict=True),start=indices.start):
            if comparison is not None:comparison.append(frame,cut=frame_index in boundaries)
            if scanner and scanner.enabled:scanner.append(frame)
            if ok:packed.append(cv2.resize(frame,(960,540),interpolation=cv2.INTER_AREA))
        if cache and indices.start%CHUNK==0:
            restored=cache.restore(indices.start,min(CHUNK,len(live)-indices.start))
        if restored:
            lo=indices.start%CHUNK
            hi=lo+len(indices)
            camera.rows.extend(restored[2][lo:hi])
            camera.icons.extend(restored[3][lo:hi])
            camera.weights=cache.ball
            detected=[(p,[]) for p,ok in zip(restored[0][lo:hi],mask,strict=True) if ok]
        else:
            camera.append(packed,mask)
            if camera.error:raise RuntimeError('Camera stream failed: '+camera.error)
            detected=infer.detect(packed)
        results=iter(zip(packed,detected,strict=True))
        for ok in mask:
            row=[]
            features=[]
            if ok:
                image,(row,_)=next(results)
                for b in row:
                    x,y=map(round,b.foot_px)
                    h=round(b.y2-b.y1)
                    radius=max(4,round(h*.26))
                    patch=image[max(0,y-h):y,max(0,x-radius):x+radius]
                    desc=DinoV2ReIDExtractor._kit_lab6(patch).astype(np.float32)
                    features.append(desc)
                    kit.observe(desc,x)
            boxes.append(row)
            labs.append(features)
            if lobby and (not symbols or symbols.get('layout','circles')=='circles'):
                camera.observe_bodies(image if ok else None,row)
        if cache and not restored and (indices.stop%CHUNK==0 or indices.stop==len(live)):
            cache.save(indices.start-indices.start%CHUNK,boxes,empty_balls[:len(boxes)],camera)
    detector.unload()
    if scanner:symbols=scanner.finish()
    camera.model=None
    camera.verifier=None
    cv2.setRNGSeed(1973)
    kit.fit()
    decision=assignment(kit,cov['kit_swatches'])
    if home_lighter=='auto':
        if decision['status']!='provisional':raise ValueError('Kit mapping unresolved: '+decision['reason'])
        if decision['flip']:kit.flip_teams()
    else:
        if kit.home_lab is None or kit.away_lab is None or abs(kit.home_lab[0]-kit.away_lab[0])<30:
            raise ValueError('Kit luminance does not separate these sides')
        flip=bool(kit.home_lab[0]>kit.away_lab[0])!=home_lighter
        if decision['status']=='provisional' and decision['flip']!=flip:
            raise ValueError('Kit mapping conflicts with supplied orientation')
        if flip:kit.flip_teams()
    if comparison is not None:
        check(93,'Comparing anonymous camera positions with the radar')
        comparison.finish(boxes,labs,kit,live,boundaries,fps,match_id,start,url,periods)
    check(94,'Matching camera contacts and lineup positions')
    from types import SimpleNamespace
    geometry=SimpleNamespace(width=960,height=540,cut_frames=sorted(boundaries),live_frame_mask=live)
    folder=Path(folder)
    folder.mkdir(exist_ok=True,parents=True)
    evidence=camera.finish(folder,match_id,geometry,boxes,labs,kit,fps,start,periods,frames=store,save_feet=capture is not None,
                           radar=(symbols,lobby.get('side')) if lobby and symbols and symbols.get('interleaved') else None)
    if resets:evidence['radar_resets']=resets
    evidence['kit_basis']='scoreboard' if home_lighter=='auto' else 'reviewed'
    if candidate:evidence['broadcast_candidate']=candidate
    lineup=write_report(folder,match_id,clubs,roster,lobby,symbols,fps,start,url,live,evidence,boundaries,
                        store=store,capture=capture,progress=lambda:check(96,'Comparing shirt markers with radar tracks'))
    return dict(status='review only',match_id=match_id,player_model=digest(MODEL),
        detections=sum(map(len,boxes)),coverage_s=read_s,screen_s=time.perf_counter()-started,frames=len(live),live=sum(live),
        kit_assignment=decision,swatches=cov['kit_swatches'],home_lab=kit.home_lab.tolist(),away_lab=kit.away_lab.tolist(),
        clock_bins=cov['clock_bins'],tags=cov['scoreboard'],final_score=cov['last_score'],
        camera=evidence,lineup=lineup,detector_batch_limit=infer.limit,oom_retries=infer.retries)


def benchmark(auto=False,contact=False,sequence=False):
    guard()
    torch.set_num_threads(3)
    cv2.setNumThreads(2)
    spec=read('pilot.json')
    if spec['fixture']['match_id']!=1653934 or spec['kit_order']!=['ACG PCS','DP ESPORT']:
        raise ValueError('Kit evidence only applies to this fixture')
    started=time.perf_counter()
    store=FrameStore()
    try:
        stream=decode_halves(store)
        decoded=time.perf_counter()-started
        name='gpu-sequence' if sequence else 'gpu-contact' if contact else ('gpu-auto-kit' if auto else 'gpu-screen')
        result=screen(store,stream['period_starts'],6,1653934,spec['kit_order'],('ACG','DP'),
                      '2-1',spec['roster'],'auto' if auto else True,LAB/name)
    finally:
        store.close()
    wall=time.perf_counter()-started
    camera=read(name+'/camera-control.json')
    result.update(decode_s=decoded,wall_s=wall,device=torch.cuda.get_device_name(),
                  reserved_mib=torch.cuda.max_memory_reserved()//2**20,hours_for_188=wall*188/3600,
                  comparison=reviewed_changes(read('review.json'),camera['changes']))
    print(result)
    save(LAB/(name+'.json'),result)


if __name__=='__main__':
    import sys
    benchmark(bool({'--auto-kit','--contact','--sequence'}.intersection(sys.argv)),'--contact' in sys.argv,'--sequence' in sys.argv)
