"""Private, content-addressed Match Room imports. There is deliberately no league DB argument."""
import argparse
from contextlib import closing,contextmanager
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tempfile
from urllib.parse import urlsplit,parse_qs

from .baseline import digest,save,now
from .hls_streamer import is_fc27_running


def twitch_source(value):
    parsed=urlsplit(value)
    if parsed.scheme!='https' or parsed.netloc.lower() not in ('www.twitch.tv','twitch.tv','m.twitch.tv'):
        raise ValueError('Expected a local recording or public Twitch video')
    match=re.fullmatch(r'/videos/([0-9]{1,20})/?',parsed.path)
    if not match:
        raise ValueError('Use a video archive link')
    times=parse_qs(parsed.query,keep_blank_values=True).get('t',['0s'])
    t=re.fullmatch(r'(?:(\d{1,3})h)?(?:(\d{1,4})m)?(?:(\d{1,6})s?)?',times[0])
    if len(times)!=1 or not t or not times[0]:
        raise ValueError('Invalid Twitch timestamp')
    start=sum(int(v or 0)*scale for v,scale in zip(t.groups(),(3600,60,1)))
    return dict(kind='twitch',vod=match[1],start=start,seconds=1200)


def local_source(value):
    import cv2
    path=Path(value.strip().strip('"')).resolve(strict=True)
    if not path.is_file() or path.suffix.lower() not in ('.mp4','.mkv','.mov','.webm','.m4v','.avi'):
        raise ValueError('Unsupported recording')
    before=path.stat()
    cap=cv2.VideoCapture(str(path))
    try:
        fps=cap.get(cv2.CAP_PROP_FPS)
        frames=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not cap.isOpened() or not 6<=fps<=300 or frames<1:
            raise ValueError('Unreadable video')
    finally:
        cap.release()
    fingerprint=digest(path)
    after=path.stat()
    if (before.st_mtime_ns,before.st_size)!=(after.st_mtime_ns,after.st_size):
        raise ValueError('Source changed during import')
    return dict(kind='local',path=str(path),sha256=fingerprint,fps=fps,frames=frames,
                seconds=round(frames/fps,3))


def identify(source):
    values=[v.strip() for v in source.split('|')]
    if len(values)>2 or not all(values):
        raise ValueError('Expected one recording or two ordered halves')
    if '://' in source:
        if len(values)!=1:
            raise ValueError('Use a single Twitch archive')
        parts=[twitch_source(values[0])]
    else:
        parts=[local_source(v) for v in values]
        if len(parts)==2 and parts[0]['sha256']==parts[1]['sha256']:
            raise ValueError('Same half supplied twice')
    keys=[p['sha256'] if p['kind']=='local' else p for p in parts]
    key=hashlib.sha256(json.dumps(keys,sort_keys=True).encode()).hexdigest()
    return key,parts


@contextmanager
def locked(folder):
    # The OS releases the writer lock on worker exit, even after a crash.
    with closing(sqlite3.connect(folder/'lock.sqlite',timeout=0)) as c:
        c.execute('BEGIN IMMEDIATE')
        try:yield
        finally:c.rollback()


def prepare(root,key):
    root.mkdir(exist_ok=True,parents=True)
    base=root.resolve()/'.private'
    folder=base/key
    if base.resolve()!=base or folder.resolve()!=folder:
        raise ValueError('Redirected collection directory')
    folder.mkdir(exist_ok=True,parents=True)
    return folder


def progress(stage,percent,message):
    if is_fc27_running():
        raise InterruptedError('Game running')
    print(f'PROGRESS|{stage}|{percent}|{message}',flush=True)


def decode(parts,fps=6):
    from .coverage import FrameStore
    import cv2
    if parts[0]['kind']=='twitch':
        from .hls_streamer import resolve_twitch_hls_url,stream_hls_slice_to_memory
        p=parts[0]
        url,_=resolve_twitch_hls_url(p['vod'],prefer_height=720)
        return stream_hls_slice_to_memory(url,p['start'],p['seconds'],fps,
                                          extract_audio=False,progress_cb=progress)
    store=FrameStore()
    starts=[]
    try:
        for i,p in enumerate(parts):
            if i:starts.append(len(store))
            cap=cv2.VideoCapture(p['path'])
            count=0
            next_sample=0
            try:
                while cap.grab():
                    if count>=round(next_sample*p['fps']/fps):
                        if next_sample%60==0:
                            progress('IMPORT',5,f'Reading recording {i+1} of {len(parts)}')
                        ok,img=cap.retrieve()
                        if not ok:raise ValueError('Unreadable video frame')
                        store.append(cv2.resize(img,(1280,720),interpolation=cv2.INTER_AREA))
                        next_sample+=1
                    count+=1
            finally:
                cap.release()
            if not count or count<p['frames']*.98 or digest(Path(p['path']))!=p['sha256']:
                raise ValueError('Incomplete or changed recording')
        return dict(frames=store,indices=range(len(store)),eff_fps=fps,period_starts=starts)
    except BaseException:
        store.close()
        raise


class PrivateChunks:
    """One local source per locked private folder. No league tables or fixture IDs."""
    mid=0
    def __init__(self,folder,key):
        self.db=folder/'detector-cache.sqlite'
        if self.db.resolve()!=self.db or folder.name!=key:raise ValueError('Invalid checkpoint path')
        self.key=key
        with closing(sqlite3.connect(self.db)) as conn,conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS vod_camera_chunks(
                match_id INTEGER, first_frame INTEGER, fingerprint TEXT NOT NULL,
                checksum TEXT NOT NULL,payload BLOB NOT NULL,saved_utc TEXT NOT NULL,
                PRIMARY KEY(match_id,first_frame))""")
            conn.execute("CREATE TABLE IF NOT EXISTS private_owner(slot INTEGER PRIMARY KEY, source TEXT)")
            conn.execute("INSERT OR IGNORE INTO private_owner VALUES(1,?)",(self.key,))
            self.verify(conn)

    def verify(self,conn):
        if conn.execute("SELECT source FROM private_owner WHERE slot=1").fetchone()!=(self.key,):
            raise ValueError('Different private recording')


def analyze(folder,manifest,stage):
    from .pipeline import run_v2_pipeline
    stream=decode(manifest['parts'])
    try:
        progress('IMPORT',8,'Starting private match review')
        stream['private_chunks']=PrivateChunks(folder,manifest['key'])
        # No VPG names, appearances, or priors cross this boundary.
        db=stage/'analysis.sqlite'
        with closing(sqlite3.connect(db)) as c:
            c.execute("CREATE TABLE player_ratings(username,primary_pos,vpg_index,current_club,current_club_slug)")
        run_v2_pipeline(video_source='Private recording',run_id=manifest['run_id'],
            home_team=manifest['home'],away_team=manifest['away'],target_fps=6,
            runs_dir=stage,db_path=db,keep_frames=True,throttle='balanced',
            pre_streamed=stream,progress_cb=progress,private=True,
            seek_offset_s=manifest['parts'][0].get('start',0))
        out=stage/manifest['run_id']
        provenance=dict(private=True,key=manifest['key'],period_starts=stream.get('period_starts',[]),
                        fps=stream['eff_fps'],parts=[{k:v for k,v in p.items() if k!='path'} for p in manifest['parts']])
        save(out/'private-source.json',provenance)
    finally:
        stream['frames'].close()


def ingest(root,source,home,away,label='',register=False):
    if not home.strip() or not away.strip() or home.strip().casefold()==away.strip().casefold():
        raise ValueError("Use two distinct team names")
    key,parts=identify(source)
    folder=prepare(root,key)
    with locked(folder):
        path=folder/'source.json'
        if path.is_symlink():raise ValueError("Invalid source link")
        if path.exists():
            manifest=json.loads(path.read_text(encoding='utf8'))
            if manifest['key']!=key:
                raise ValueError('Collection mismatch')
            if (home,away)!=(manifest['home'],manifest['away']):
                raise ValueError('This source already belongs to a different private fixture')
            manifest['parts']=parts
        else:
            title=re.sub('[^a-z0-9_-]+','_',label.lower()).strip('_-')[:36] or 'match'
            manifest=dict(run_id=f'private_{title}_{key[:16]}',key=key,parts=parts,
                          home=home,away=away,created=now(),status='saved')
        rid=manifest['run_id']
        if not re.fullmatch('private_[a-z0-9_-]{1,36}_'+key[:16],rid):
            raise ValueError('Invalid private identifier')
        target=root.resolve()/rid
        if target.resolve()!=target:raise ValueError('Redirected run')
        if target.exists():
            if (not (target/'match_analysis.json').is_file() or
                    json.loads((target/'private-source.json').read_text(encoding='utf8'))['key']!=key):
                raise ValueError('Run name occupied')
            manifest['status']='ready'
            save(path,manifest)
            return rid,'ready'
        manifest['status']='saved'
        save(path,manifest)
        if register or is_fc27_running():
            return rid,'saved'
        try:
            manifest['status']='analyzing'
            save(path,manifest)
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                stage=Path(temp)
                analyze(folder,manifest,stage)
                out=stage/rid
                if not (out/'match_analysis.json').is_file() or not (out/'private-source.json').is_file():
                    raise ValueError('Missing staged review')
                out.rename(target)
            cache=folder/'detector-cache.sqlite'
            if cache.is_file() and cache.resolve()==cache:
                try:cache.unlink()
                except OSError:pass
            manifest['status']='ready'
        except InterruptedError:
            manifest['status']='saved'
        except Exception:
            manifest['status']='retry'
            raise
        finally:
            save(path,manifest)
        return rid,manifest['status']


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for arg in ('video','home','away','runs-dir'):parser.add_argument('--'+arg,required=True)
    parser.add_argument('--label',default='')
    parser.add_argument('--register',action='store_true')
    args=parser.parse_args()
    print('PROGRESS|IMPORT|1|Checking private recording',flush=True)
    try:
        rid,status=ingest(Path(args.runs_dir),args.video,args.home,args.away,args.label,args.register)
        print(f'PRIVATE|{status}|{rid}',flush=True)
    except Exception as e:
        print('PRIVATE|error|'+type(e).__name__,flush=True)
        raise SystemExit(1)

