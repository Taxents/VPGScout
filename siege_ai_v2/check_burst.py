"""Measure dense kickoff reads from three real VPG openings. Only save detections."""
import time
from .baseline import LAB
from .ball_data import read
from .check_openings import CASES,VOD
from .lineup_report import save_evidence
from .lineup_tracking import make_report
from .kickoff_burst import scan
from .gpu_bench import guard
from .hls_streamer import resolve_twitch_hls_url


def capture():
    guard()
    url,_=resolve_twitch_hls_url(VOD,prefer_height=720)
    for mid,base,clubs,tags in CASES:
        guard()
        sample=read(f'layout-{mid}/detections.json')
        info=read(f'handles-{mid}.json')
        symbols=sample['symbols']
        layout=symbols.get('layout','circles')
        tr=make_report(symbols['rows'],6,info['lobby'],info['players'],base,sample['live'],sample['cuts'],layout)
        t=time.perf_counter()
        values=scan(url,int(tr['opening_s'])-1,layout)
        values.update(match_id=mid,source=VOD,elapsed=time.perf_counter()-t)
        save_evidence(LAB/f'layout-{mid}'/'burst.json',values)
        print(mid,tr['opening_s'],values['elapsed'],flush=True)


if __name__=='__main__':capture()
