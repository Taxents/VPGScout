"""Read the overhead gamertag at previously detected controller markers.
Suggestions are evidence for manual review only. Never assign an action or an EA ID.
"""
import json
import re
import time
from itertools import groupby
from contextlib import closing

import cv2
import numpy as np
from rapidfuzz.fuzz import ratio

from .baseline import LAB, ROOT, digest, save
from .observations import low_priority, objects
from .review_store import Store


def text_strip(frame, marker):
    """Locate the label next to the icon in the same 540p coordinate space."""
    if frame.shape[:2] != (540,960):
        frame = cv2.resize(frame,(960,540),interpolation=cv2.INTER_AREA)
    x,y = marker[:2]
    y -= 50
    left = max(0,x-54)
    band = frame[y-3:y+18,left:x+60]
    if band.shape[0] != 21:
        return
    mask = cv2.threshold(cv2.cvtColor(band,cv2.COLOR_BGR2GRAY),175,255,0)[1]
    matches = []
    for u,v,w,h,area in objects(mask).tolist():
        if v != 3 or not (13<=w<=19 and 11<=h<=16 and 70<area<205):
            continue
        start = u+w
        cols = np.flatnonzero(mask[6:15,start:start+63].any(axis=0))
        if len(cols)<9 or cols[0]>7:
            continue
        gaps = np.flatnonzero(np.diff(cols)>6)
        end = cols[gaps[0]] if len(gaps) else cols[-1]
        if abs(left+u+int((w+end+1)/2)-x)>1:
            continue
        strip = band[5:16,start:start+int(end)+3]
        matches.append(cv2.resize(strip,None,fx=4,fy=4,interpolation=cv2.INTER_CUBIC))
    if len(matches)==1:
        return matches[0]


def normal(s):
    return re.sub('[^a-z0-9]','',s.casefold())


def vote(text,confidence,side,roster):
    key = normal(text)
    if confidence<.55 or len(key)<5 or key.isdigit():
        return
    ranked = sorted(((ratio(key,normal(p['name'])),i) for i,p in enumerate(roster)),reverse=True)
    if len(ranked)<2:
        return
    score,index = ranked[0]
    player = roster[index]
    if score<80 or score-ranked[1][0]<15 or player['side']!=side:
        return
    return dict(uid=player['uid'],similarity=round(score,1))


def windows(readings):
    """Require independent timestamps and sustained, unambiguous readings."""
    span = []
    for r in readings:
        if span:
            last = span[-1]
            if (r['period']!=last['period'] or r['segment']!=last['segment']
                    or r['side']!=last['side'] or not 0<r['s']-last['s']<=.5
                    or r['uid']!=last['uid'] or np.hypot(r['x']-last['x'],r['y']-last['y'])>125):
                if len(span)>=3 and span[-1]['s']-span[0]['s']>=.32:
                    yield span
                span = []
        span.append(r)
    if len(span)>=3 and span[-1]['s']-span[0]['s']>=.32:
        yield span


def crops(observations,files):
    for period,rows in groupby(observations,key=lambda r:r['period']):
        f = files[period-1]
        path = (ROOT/f['path']).resolve()
        if ROOT not in path.parents or digest(path)!=f['sha256']:
            raise ValueError('Source mismatch')
        cap = cv2.VideoCapture(str(path),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,2])
        try:
            if not cap.isOpened():
                raise OSError('Video unavailable')
            pos = segment = 0
            for row in rows:
                if not row['live'] or len(row['markers'])>1:
                    segment += 1
                    continue
                if not row['markers']:
                    continue
                frame_no = round(row['s']*cap.get(5))
                while pos<=frame_no:
                    if not cap.grab():
                        raise OSError('Truncated video')
                    pos+=1
                ok,frame = cap.retrieve()
                if not ok:
                    raise OSError('Unreadable frame')
                m = row['markers'][0]
                strip = text_strip(frame,m)
                if strip is not None:
                    yield strip,dict(period=period,segment=segment,s=row['s'],x=m[0],y=m[1],side=m[2])
        finally:
            cap.release()


def scan():
    from rapidocr_onnxruntime import RapidOCR
    from itertools import islice
    low_priority()
    start = time.monotonic()
    info = json.loads((LAB/'pilot.json').read_text(encoding='utf8'))
    run = json.loads((LAB/'observation-6.json').read_text())['run']
    ocr = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1,use_angle_cls=False)
    reads = []
    with closing(Store()) as store:
        spec = json.loads(store.db.execute('SELECT spec FROM runs WHERE id=?',(run,)).fetchone()[0])
        if (spec['match']!=info['fixture']['match_id'] or
                [p['sha256'] for p in spec['files']]!=[p['sha256'] for p in info['files']]):
            raise ValueError('Foreign observation run')
        source = crops(store.observations(run),info['files'])
        while batch:=list(islice(source,32)):
            results,_ = ocr.text_recognizer([a for a,_ in batch])
            for (_,r),(text,conf) in zip(batch,results,strict=True):
                match = vote(text,conf,r['side'],info['roster'])
                reads.append(dict(r,text=text,confidence=round(float(conf),3),**(match or {})))
    spans = []
    for group in windows(r for r in reads if 'uid' in r):
        a,b = group[0],group[-1]
        spans.append(dict(period=a['period'],start=a['s'],end=b['s'],side=a['side'],uid=a['uid'],
                          samples=[[r['s'],r['text'],r['similarity']] for r in group]))
    result = dict(run=run,engine=digest(__file__),manifest=digest(LAB/'pilot.json'),
                  elapsed_s=round(time.monotonic()-start,2),spans=spans,readings=reads)
    save(LAB/'tag-evidence.json',result)
    print(len(reads),'crops',len(spans),'spans',len(set(s['uid'] for s in spans)),'roster candidates',result['elapsed_s'],'seconds')


if __name__=='__main__':
    scan()
