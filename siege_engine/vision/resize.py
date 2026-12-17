"""Exact 3:2 display resize for 1080p sources, before temporal sampling."""
from functools import lru_cache
import logging

import torch

from . import ops
from .kernels import compile_kernel


_SOURCE = r"""
extern "C" __global__ void down3to2(
    const unsigned char* __restrict__ src,
    unsigned char* __restrict__ dst) {
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    if (i >= 1280*720) return;
    int x = i%1280, y = i/1280;
    int sx = (3*x)/2, sy = (3*y)/2;
    int u = 1 + 2*(x&1), v = 1 + 2*(y&1);
    // The sample centres land on quarter-pixels. This is the exact
    // bilinear formula for align_corners=false, including ties to even.
    int p = (sy*1920+sx)*3;
    #pragma unroll
    for(int c=0;c<3;c++) {
        int top = (4-u)*src[p+c]+u*src[p+3+c];
        int bot = (4-u)*src[p+5760+c]+u*src[p+5763+c];
        int value = (4-v)*top+v*bot;
        dst[i*3+c] = (value+7+((value>>4)&1))>>4;
    }
}
"""


def downsample(frame,kernel,*,out=None):
    if (not frame.is_cuda or frame.dtype!=torch.uint8 or not frame.is_contiguous()
            or frame.shape!=(1080,1920,3)):
        raise ValueError("Expected one contiguous 1080p device image")
    if out is None:
        out=torch.empty((720,1280,3),dtype=torch.uint8,device=frame.device)
    elif (out.device!=frame.device or out.shape!=(720,1280,3) or out.dtype!=frame.dtype
          or not out.is_contiguous() or out.untyped_storage().data_ptr()==frame.untyped_storage().data_ptr()):
        raise ValueError("Invalid display resize destination")
    kernel(grid=((720*1280+255)//256,1,1),block=(256,1,1),args=[frame,out])
    return out


@lru_cache(maxsize=1)
def verified(device):
    if torch.version.hip:
        return None
    try:
        kernel=compile_kernel(device,_SOURCE,"down3to2")
    except (OSError,RuntimeError,TypeError,ImportError,AttributeError,ValueError) as exc:
        logging.getLogger("studio").info("PyTorch display resize (%s)",type(exc).__name__)
        return None
    generator=torch.Generator(device=device).manual_seed(1514)
    t=torch.randint(0,256,(1080,1920,3),device=device,dtype=torch.uint8,generator=generator)
    if not torch.equal(downsample(t,kernel),ops.rgb_at(t[None],720,1280)[0]):
        logging.getLogger("studio").warning("Display resize parity failed")
        return None
    return kernel
