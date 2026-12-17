"""Evaluate without writing crops or changing the installed reader."""
from .train_disc_window import *
from .check_temporal import measure
from .radar_observations import extract


@torch.inference_mode()
def detect(net,batch):
    raw=torch.from_numpy(np.stack(batch)).cuda().float().permute(0,3,1,2)
    x=raw.unfold(0,7,1).permute(0,4,1,2,3).flatten(1,2)
    sh,col=net(((x-90)/64).contiguous(memory_format=torch.channels_last))
    sh=sh.softmax(1)
    return extract(torch.cat([sh[:,:4],sh[:,4:]*col.softmax(1)],1),batch[3:-3])


def check(url,start,duration,left,tag,net,base):
    batch=[]
    a,b=[],[]
    def flush():
        a.extend(detect(net,batch))
        b.extend(measure(base,batch[2:-2]))
        del batch[:-6]
    for im in crops(url,start,duration,hz=6,left=left):
        if not batch:batch.extend([im]*3)
        batch.append(im)
        if len(batch)==30:flush()
    batch.extend([im]*3)
    if len(batch)>6:flush()
    assert len(a)==len(b)==duration*6
    fields={}
    for name,rows in [('window',a),('base',b)]:
        fields[name]=np.concatenate(rows)
        fields[name+'_offsets']=np.cumsum([0]+list(map(len,rows)))
        print(tag,name,len(a),sum((row[:,7]>=165).sum() for row in rows),flush=True)
    np.savez_compressed(LAB/('window-'+tag+'.npz'),**fields,start=start,left=left,model=digest(OUTPUT))


def run():
    guard()
    torch.set_num_threads(2)
    cv2.setNumThreads(2)
    net=TemporalRadar()
    net.body[0]=torch.nn.Conv2d(21,40,3,padding=1,bias=False)
    base=TemporalRadar()
    for model,file in [(net,OUTPUT),(base,PARENT)]:
        model.load_state_dict(torch.load(file,weights_only=True,map_location='cpu'))
        model.to('cuda',memory_format=torch.channels_last).eval()
    url,_=resolve_twitch_hls_url('2954983023',prefer_height=720)
    check(url,4970,900,528,'siege',net,base)
    check(url,5500,60,780,'empty',net,base)
    url,_=resolve_twitch_hls_url('2954983539',prefer_height=720)
    check(url,3043,680,528,'vill',net,base)


if __name__=='__main__':run()
