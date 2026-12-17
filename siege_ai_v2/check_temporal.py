"""One source decode, three temporal rates, no source frames retained."""
import json,subprocess,time
import numpy as np
import torch
from .baseline import LAB,digest,save
from .temporal_radar import TemporalRadar,WEIGHTS,guard
from .classic_radar import LABELS
from .hls_streamer import resolve_twitch_hls_url,find_ffmpeg_exe
from .lineup_tracking import symbol_tracks
from .radar_observations import extract


@torch.inference_mode()
def measure(model,images,**options):
    image=torch.from_numpy(np.stack(images)).to('cuda').float().permute(0,3,1,2)
    batch=(torch.cat((image[:-2],image[1:-1],image[2:]),1)-90)/64
    shape,colour=model(batch.contiguous(memory_format=torch.channels_last))
    shape=shape.softmax(1)
    scores=torch.cat((shape[:,:4],shape[:,4:]*colour.softmax(1)),1)
    return extract(scores,images[1:-1],**options)


def peaks(row):
    result=[]
    for x,y,c,o,b,r,k,q,*_ in row.tolist():
        v,s=max([(o,1),(b,2),(r,3),(q,k)])
        if v>=108:result.append([x,y,s,round(v/255,3)])
    return result


def generate(url,start,duration):
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
        '-ss',str(start),'-t',str(duration),'-threads','2','-i',url,'-an','-filter_threads','1',
        '-vf','fps=60,scale=1280:720,crop=224:128:528:566',
        '-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    model=TemporalRadar()
    model.load_state_dict(torch.load(WEIGHTS,map_location='cpu',weights_only=True))
    model.to('cuda',memory_format=torch.channels_last).eval()
    samples={6:[],12:[],15:[]}
    times={hz:0. for hz in samples}
    batches={hz:[] for hz in samples}
    def flush(hz):
        batch=batches[hz]
        if len(batch)<3:return
        t=time.perf_counter()
        samples[hz].extend(measure(model,batch))
        times[hz]+=time.perf_counter()-t
        del batch[:-2]
    with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
        try:
            n=224*128*3
            i=0
            while True:
                if i%900==0:
                    guard()
                    if i%5400==0:print('Source seconds',i//60,flush=True)
                buf=proc.stdout.read(n)
                if len(buf)!=n:break
                for hz in samples:
                    step=60//hz
                    if i%step!=(step-1)//2:continue
                    im=np.frombuffer(buf,np.uint8).reshape((128,224,3))
                    if not i//step:batches[hz].append(im)
                    batches[hz].append(im)
                    if len(batches[hz])==26:flush(hz)
                i+=1
            if proc.wait(timeout=15) or i!=duration*60:raise RuntimeError(('Incomplete source',i))
            for hz,batch in batches.items():
                batch.append(batch[-1])
                flush(hz)
                assert len(samples[hz])==duration*hz
        finally:
            if proc.poll() is None:proc.kill()
    return samples,times


def compare(samples):
    from .check_paired_radar import fixture
    data,d=fixture()
    labels=json.loads((LAB/'radar-samples.json').read_text())
    output={}
    for hz,rows in samples.items():
        obs=symbol_tracks([peaks(row) for row in rows],hz)
        correct=missing=misplaced=0
        for key,points in labels['labels'].items():
            t=round(((int(key)+.5)/6+labels['start']-4970)*hz-.5)
            for name,xy in points.items():
                p=obs[t].get(LABELS.index(name))
                if not p:missing+=1
                elif np.linalg.norm(np.subtract(p[:2],xy))<=3:correct+=1
                else:misplaced+=1
        counts={}
        for slot in data['tracking']['slots']:
            k=slot['symbol']
            hit=bad=lost=added=0
            for i,f in enumerate(data['tracking']['frames']):
                if not d['live'][i]:continue
                t=round((i+.5)*hz/6-.5)
                raw=next((p for p in f['team'] if p[0]==k),None)
                q=obs[t].get(k)
                if not raw:
                    if q:added+=1
                elif not q:lost+=1
                elif np.linalg.norm(np.subtract(q[:2],raw[1:3]))<=3:hit+=1
                else:bad+=1
            counts[slot['role']]=dict(agree=hit,disagree=bad,miss=lost,extra=added)
        output[hz]=dict(correct=correct,missing=missing,misplaced=misplaced,roles=counts)
        print(hz,correct,missing,misplaced,counts['RCB'],flush=True)
    return output


if __name__=='__main__':
    guard()
    torch.set_num_threads(2)
    url,_=resolve_twitch_hls_url('2954983023',prefer_height=720)
    t=time.monotonic()
    samples,times=generate(url,4970,900)
    for hz,rows in samples.items():
        np.savez_compressed(LAB/f'motion-peaks-{hz}.npz',points=np.concatenate(rows),
            offsets=np.cumsum([0]+[len(r) for r in rows]),model=digest(WEIGHTS),vod='2954983023',start=4970,hz=hz)
    save(LAB/'motion-benchmark.json',dict(seconds=time.monotonic()-t,inference=times,
        model=digest(WEIGHTS),source='2954983023',start=4970,checks=compare(samples)))
