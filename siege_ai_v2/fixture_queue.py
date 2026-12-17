"""Foreground camera queue. Each capture process releases CUDA on guard pause."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
from .hls_streamer import is_fc27_running


def finished(base,target,name):
    folder=target/name
    if not folder.exists():return False
    manifest=json.loads((folder/'manifest.json').read_bytes())
    payload=(folder/'timeline.json').read_bytes()
    if hashlib.sha256(payload).hexdigest()!=manifest['revision']:raise ValueError('Damaged revision')
    meta=json.loads(payload)
    control=json.loads((base/name/'timeline.json').read_bytes())
    if (meta.get('sensor_mode')!='camera_radar' or meta['analysis_eligible'] is not False
            or any(meta[k]!=control[k] for k in ('id','vod','start','fps'))
            or len(meta['frames'])!=len(control['frames'])):raise ValueError('Different fixture')
    result=json.loads((folder/'evaluation.json').read_bytes())
    if result['coverage']['live']!=result['after']['ticks']//5:raise ValueError('Incomplete evaluation')
    return True


def run(names,base,cache,target):
    failures=[]
    for name in names:
        if finished(base,target,name):
            print(name,'already evaluated',flush=True)
            continue
        while True:
            if is_fc27_running():
                print(name,'waiting for game guard',flush=True)
                while is_fc27_running():time.sleep(30)
            print(name,'starting guarded camera trial',flush=True)
            code=subprocess.call([sys.executable,'-u','-m','siege_ai_v2.fixture_camera',
                                  name,str(base),str(cache),str(target)])
            if code==75:
                print(name,'capture paused, completed blocks retained',flush=True)
                time.sleep(30)
                continue
            if code or not finished(base,target,name):failures.append(name)
            break
    if failures:raise RuntimeError('Camera trials failed for '+', '.join(failures))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for arg in ('base','cache','target'):parser.add_argument(arg,type=Path)
    parser.add_argument('names',nargs='+',choices=['mindset','villarreal','noir'])
    args=parser.parse_args()
    run(args.names,args.base,args.cache,args.target)
