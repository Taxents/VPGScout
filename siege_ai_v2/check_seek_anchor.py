"""Compare zero-based six-Hz sample grids with full-length reference decodes."""
from .check_seek_bias import decode,compare,resolve_twitch_hls_url,save,LAB


def run():
    report=[]
    for vod,start in [('2953157619',1480),('2953135352',3545.548),('2954983023',4970)]:
        url,_=resolve_twitch_hls_url(vod,prefer_height=720)
        offsets=(157,568,579) if start==1480 else (8,19)
        # Keep the long reference bounded by taking only the requested local windows.
        from .adapt_temporal import crops
        groups={t:[] for t in offsets}
        for i,im in enumerate(crops(url,start,max(offsets)+11,hz=6)):
            for t in offsets:
                if -12<=i-6*t<48:groups[t].append(im)
        import numpy as np
        for t in offsets:
            ref=np.stack(groups[t])
            sample=decode(url,start+t,6,4,anchor=True)
            row=dict(vod=vod,start=start,offset=t,**compare(ref,sample,12))
            report.append(row)
            print(row,flush=True)
        save(LAB/'seek-anchor.json',report)


if __name__=='__main__':run()
