"""Capture numeric detections for the registered opposing view. No video retained."""
from .baseline import LAB
from .check_full_opponent import source
from .hls_streamer import resolve_twitch_hls_url
from .second_camera import capture
from .gpu_bench import guard
from .revision import encode
import cv2,torch


if __name__=="__main__":
    guard()
    cv2.setNumThreads(2)
    torch.set_num_threads(2)
    pair=source()
    url,height=resolve_twitch_hls_url(pair["views"][1]["vod"],prefer_height=720)
    print("Other feed",height,flush=True)
    margins={}
    _,data=capture(url,pair,pair["windows"][0]["shift"],1480,6085,guard,margins)
    target=LAB/"noir-secondary-camera.json"
    target.write_bytes(encode(dict(mid=pair["mid"],primary=pair["views"][0]["vod"],vod=pair["views"][1]["vod"],start=1480,fps=6,rows=data,margins=margins)))
    print(len(data),flush=True)
