"""Retry expensive per-image work only. Tracking, identity and decisions always run again."""
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import time
import zlib

from .batching import camera_batches
from .stage2_detectors import DetectedBox

CHUNK=120


def signature(detector,batch_size,fps,offset,source,periods,*,include_camera=True):
    import torch,cv2,transformers
    from PIL import __version__ as pil
    from huggingface_hub import snapshot_download
    from .camera_stream import fingerprint
    from .baseline import digest
    folder=Path(detector.model_id)
    if not folder.is_dir():
        folder=Path(snapshot_download(detector.model_id,local_files_only=True))
    # Pin the processor and detector to the exact snapshot fingerprinted here.
    detector.model_id=str(folder)
    files={p.name:digest(p) for p in sorted(folder.iterdir()) if p.is_file()}
    for name in ('batching','camera_resume','camera_ball','camera_stream','observations',
                 'stage1_calibration','stage2_detectors','coverage','config'):
        files[name]=digest(Path(__file__).with_name(name+'.py'))
    ball=fingerprint() if include_camera else None
    info=[files,ball,torch.__version__,torch.version.cuda,torch.backends.cudnn.version(),
          torch.cuda.get_device_name(),cv2.__version__,transformers.__version__,pil,
          detector.conf_player,detector.conf_ball,batch_size,fps,offset,str(source),list(periods)]
    return sha256(json.dumps(info,sort_keys=True).encode()).digest(),ball


def pack(box):
    return [box.x1,box.y1,box.x2,box.y2,box.conf,box.cls_name,
            [float(v) for v in box.foot_px],box.source]


def unpack(row):
    x1,y1,x2,y2,conf,kind,foot,source=row
    return DetectedBox(x1,y1,x2,y2,conf,kind,tuple(foot),source)


class Chunks:
    def __init__(self,db,job,frames,live,key,ball):
        self.db=db
        self.job=job
        self.ball=ball
        self.keys={}
        self.metrics=dict(restored=0,saved=0,bytes_written=0)
        if len(frames.hashes)!=len(live):raise ValueError('Missing frame fingerprints')
        for s in range(0,len(live),CHUNK):
            h=sha256(key)
            h.update(bytes(map(bool,live[s:s+CHUNK])))
            h.update(b''.join(frames.hashes[s:s+CHUNK]))
            self.keys[s]=h.hexdigest()

    def restore(self,s,n):
        with closing(sqlite3.connect(self.db,timeout=10)) as conn:
            row=conn.execute("""SELECT checksum,payload FROM vod_camera_chunks
                WHERE match_id=? AND first_frame=? AND fingerprint=?""",
                (self.job.mid,s,self.keys[s])).fetchone()
        if not row or sha256(row[1]).hexdigest()!=row[0]:return
        try:
            p,b,r,i=json.loads(zlib.decompress(row[1]))
            if any(len(part)!=n for part in (p,b,r,i)):return
            result=([[unpack(box) for box in boxes] for boxes in part] for part in (p,b))
            players,balls=result
        except (ValueError,TypeError,zlib.error):
            return
        self.metrics['restored']+=n
        return players,balls,r,i

    def save(self,s,players,balls,camera):
        if camera is None:
            if self.ball is not None:raise ValueError('Missing camera channel')
            rows=icons=[None]*(len(players)-s)
        else:
            if camera.error or camera.weights not in (None,self.ball):return
            rows,icons=camera.rows[s:],camera.icons[s:]
        if not len(players)-s==len(balls)-s==len(rows)==len(icons):raise ValueError('Partial camera chunk')
        data=[[[pack(box) for box in boxes] for boxes in part[s:]] for part in (players,balls)]
        data.extend((rows,icons))
        body=zlib.compress(json.dumps(data,allow_nan=False,separators=(',',':')).encode(),1)
        with closing(sqlite3.connect(self.db,timeout=10)) as conn,conn:
            conn.execute('BEGIN IMMEDIATE')
            self.job.verify(conn)
            conn.execute("""INSERT OR REPLACE INTO vod_camera_chunks VALUES(?,?,?,?,?,datetime('now'))""",
                (self.job.mid,s,self.keys[s],sha256(body).hexdigest(),body))
        self.metrics['saved']+=len(players)-s
        self.metrics['bytes_written']+=len(body)


def detect(frames,live,size,inference,camera,pause,progress,cache=None):
    if cache and ((camera is None)!=(cache.ball is None) or CHUNK%size):raise ValueError('Unsupported checkpoint configuration')
    players,balls=[],[]
    step=CHUNK if cache else max(1,len(frames))
    for start in range(0,len(frames),step):
        end=min(start+step,len(frames))
        hit=cache.restore(start,end-start) if cache and (camera is None or not camera.error) else None
        if hit:
            p,b,r,i=hit
            players.extend(p)
            balls.extend(b)
            if camera is not None:
                camera.rows.extend(r)
                camera.icons.extend(i)
                camera.weights=cache.ball
            progress(end)
            continue
        for indices,batch in camera_batches(frames,live,size,inference.detector.device=='cuda',start,end):
            detected=iter(inference.detect(batch))
            if camera is not None:camera.append(batch,live[indices.start:indices.stop])
            for i in indices:
                p,b=next(detected) if live[i] else ([],[])
                players.append(p)
                balls.append(b)
            if pause>0:time.sleep(pause)
            if indices.start%(size*5)==0:progress(indices.start)
        if cache:cache.save(start,players,balls,camera)
    return players,balls

