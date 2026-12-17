"""Stratified manual marker audit on a frozen Siege fixture, without persisting images."""
import base64,json,math,random,subprocess
import cv2,numpy as np
from .baseline import LAB,save
from .ball_data import read
from .hls_streamer import find_ffmpeg_exe,resolve_twitch_hls_url
from .gpu_bench import guard

VOD='2954983023'


def source():
    raw=(LAB/'guarded-lineup.html').read_text(encoding='utf8')
    data=json.JSONDecoder().raw_decode(raw.split('const data=',1)[1])[0]
    tr=data['tracking']
    if (data['match_id'],data['vod'],tr['start'],len(tr['frames']),tr['fps'])!=(1658021,VOD,4970,5400,6):
        raise ValueError('Different source')
    return data


def sample(data):
    rng=random.Random(4792)
    frames=data['tracking']['frames']
    choices=[]
    for symbol in range(4,15):
        visible={i:(x,y,seg) for i,f in enumerate(frames) for k,x,y,seg,q in f['team']
                 if k==symbol and q>=.82}
        for start,end in ((100,2500),(2970,5350)):
            crowded=[]
            returning=[]
            for i,(x,y,seg) in visible.items():
                if not start<=i<end or i+3 not in visible or visible[i+3][2]!=seg:continue
                if i-3 in visible and visible[i-3][2]==seg:
                    if any(k!=symbol and q>=.82 and math.dist((x,y),(a,b))<8
                           for k,a,b,s,q in frames[i]['team']):
                        crowded.append(i)
                elif all(i-j not in visible for j in range(1,7)):
                    returning.append(i)
            for reason,group in (('crowded',crowded),('return',returning)):
                if not group:continue
                t=rng.choice(group)
                ids=[t-3,t,t+3] if reason=='crowded' else [t,t+3]
                choices.append(dict(kind=reason,symbol=symbol,samples=[[i,*visible[i]] for i in ids]))
    rng.shuffle(choices)
    return choices


def panels():
    guard()
    data=source()
    choices=sample(data)
    manifest=dict(fixture=data['match_id'],source=VOD,track_key=data['track_key'],
        start=4970,fps=6,items=choices)
    path=LAB/'identity-samples.json'
    if path.exists() and read(path.name)!=manifest:raise ValueError('Different audit sample')
    save(path,manifest)
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    indices=sorted({i for c in choices for i,x,y,seg in c['samples']})
    targets=set(indices)
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
         '-ss','4970','-t','900','-i',url,'-map','0:v:0','-an','-vf',
         'fps=6,scale=1280:720,crop=224:128:528:566',
         '-fps_mode','passthrough','-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    crops={}
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as p:
        try:
            for i in range(5400):
                if i%180==0:guard()
                raw=p.stdout.read(224*128*3)
                if len(raw)!=224*128*3:raise ValueError(f'Incomplete footage at {i}')
                if i in targets:crops[i]=np.frombuffer(raw,np.uint8).reshape(128,224,3)
        finally:
            if p.poll() is None:p.terminate()
    tiles=[]
    for n,item in enumerate(choices):
        row=[]
        for i,x,y,seg in item['samples']:
            f=crops[i][y-10:y+11,x-10:x+11]
            # Zoom and increase contrast on faded samples without altering the
            # hue or position of the centre dot. Four white tick marks show centre.
            a=f.astype(float)
            if np.std(a[:,:,2])<36:
                a=(a-np.median(a,axis=(0,1)))*3.2+np.array([60,90,60])
            tile=cv2.resize(np.clip(a,0,255).astype('uint8'),(105,105),interpolation=cv2.INTER_NEAREST)
            tile[52,25:38]=tile[52,67:80]=tile[25:38,52]=tile[67:80,52]=(255,255,255)
            row.append(tile)
        if len(row)==2:row.insert(0,np.zeros_like(row[0]))
        line=cv2.copyMakeBorder(np.hstack(row),0,5,27,5,cv2.BORDER_CONSTANT)
        cv2.putText(line,str(n),(1,45),0,.42,(210,210,210))
        tiles.append(line)
    while len(tiles)%4:tiles.append(np.zeros_like(tiles[0]))
    img=np.vstack([np.hstack(tiles[i:i+4]) for i in range(0,len(tiles),4)])
    print(base64.b64encode(cv2.imencode('.jpg',img,[cv2.IMWRITE_JPEG_QUALITY,94])[1]).decode())


def compare():
    from collections import Counter
    from .classic_radar import LABELS
    from pathlib import Path
    raw=source()
    labels=json.loads(Path(__file__).with_name('identity_labels.json').read_text(encoding='utf-8-sig'))
    record=read('identity-samples.json')
    if (record['fixture']!=labels['fixture'] or record['source']!=labels['source']
        or record['track_key']!=raw['track_key'] or record['items']!=sample(raw)):
        raise ValueError('Different identity audit sample')
    summary=Counter()
    details=[]
    for n,(item,colour) in enumerate(zip(record['items'],labels['second_look'],strict=True)):
        predicted=LABELS[item['symbol']]
        verdict='unclear' if colour=='?' else 'agreed' if predicted==colour else 'disagreed'
        summary[verdict]+=1
        details.append(dict(window=n,kind=item['kind'],predicted=predicted,inspection=colour,
                            verdict=verdict,samples=item['samples']))
    save(LAB/'identity-colours.json',dict(method=labels['method'],fixture=record['fixture'],source=VOD,
        track_key=raw['track_key'],counts=summary,windows=details))
    print(summary)


if __name__=='__main__':
    import sys
    if '--compare' in sys.argv:compare()
    else:panels()
