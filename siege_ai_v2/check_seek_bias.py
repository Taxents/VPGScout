"""Check HLS seek reproducibility against a continuously decoded passage."""
import numpy as np,subprocess
from .adapt_temporal import guard,resolve_twitch_hls_url,find_ffmpeg_exe
from .baseline import LAB,save


def decode(url,t,seconds,lead=0,anchor=False):
    guard()
    n=seconds*6
    filters=f'fps=6,scale=1280:720,crop=224:128:528:566'
    if anchor:filters=filters.replace('fps=6,','fps=6:start_time=0,')
    if lead:filters+=f',trim=start_frame={lead*6},setpts=PTS-STARTPTS'
    cmd=[find_ffmpeg_exe(),'-nostdin','-loglevel','error','-rw_timeout','15000000',
         '-ss',str(t-lead),'-t',str(seconds+lead+1),'-threads','2','-i',url,'-an','-filter_threads','1',
         '-vf',filters,'-frames:v',str(n),'-pix_fmt','bgr24','-f','rawvideo','pipe:1']
    try:
        p=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=45)
    except subprocess.TimeoutExpired:raise RuntimeError('Source timeout') from None
    if p.returncode or len(p.stdout)!=n*224*128*3:raise RuntimeError('Source length')
    return np.frombuffer(p.stdout,np.uint8).reshape(n,128,224,3)


def compare(full,sample,i):
    errors=[]
    for lag in range(-12,13):
        window=full[i+lag:i+lag+len(sample)]
        errors.append(float(np.abs(window.astype(np.float32)-sample).mean()))
    repeated=sum(np.array_equal(sample[j],sample[0]) for j in range(len(sample)))
    return dict(exact=bool(np.array_equal(sample,full[i:i+len(sample)])),first_repeat=repeated,best_lag=int(np.argmin(errors))-12,
                error=round(min(errors),3),direct=round(errors[12],3))


def run():
    report=[]
    for vod,start in [('2953157619',2040),('2953135352',3545.548),('2954983023',4970)]:
        url,_=resolve_twitch_hls_url(vod,prefer_height=720)
        ref=decode(url,start,34)
        for offset in (8,19):
            for lead in (0,4):
                short=decode(url,start+offset,6,lead)
                r=compare(ref,short,offset*6)
                row=dict(vod=vod,start=start,offset=offset,lead=lead,**r)
                print(row,flush=True)
                report.append(row)
        save(LAB/'seek-bias.json',report)
    assert all(r['exact'] for r in report if r['lead'])


if __name__=='__main__':run()
