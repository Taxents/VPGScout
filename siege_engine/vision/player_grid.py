"""Sample the PlayerNet grid and its contact windows directly from the display ring.

The training path uses bilinear float32 followed by round-to-even bytes.
Coordinates are local to the 512-square window before translation. Even a
mathematically equivalent change of FMA order changes some half-way cases.
The stream is certified on both geometries before graph capture.
"""
from functools import lru_cache
import logging

import torch

from . import ops
from .kernels import compile_kernel


_SOURCE=r"""
__device__ inline float lerp_byte(float a, float b, float w) {
    return __fmaf_rn(1.0f-w,a,w*b);
}
extern "C" __global__ void player_grid(
    const unsigned char* __restrict__ rgb, unsigned char* __restrict__ out,
    const long long* frames, const long long* origin,
    int source_width, int n, int crop) {
    int w = crop ? 384 : 960;
    int h = crop ? 384 : 540;
    int i = blockDim.x * blockIdx.x + threadIdx.x;
    if (i>=w*h) return;
    int z = blockIdx.y;
    int dst = (z*w*h+i)*3;
    int frame = z, x0=0, y0=0;
    if (crop) {
        long long id=frames[z], x=origin[2*z], y=origin[2*z+1];
        // Scheduled on the CPU, also check before any device pointer offset.
        if (id<0 || id>=n || x<0 || y<0 || x>576 || y>156) {
            out[dst]=out[dst+1]=out[dst+2]=0;
            return;
        }
        frame=(int)id;
        x0=(int)x;
        y0=(int)y;
    }
    int x=i%w,y=i/w;
    if (source_width==960) {
        int p=(((frame*540+y0+y)*960+x0+x)*3);
        #pragma unroll
        for (int c=0;c<3;c++) out[dst+c]=rgb[p+c];
        return;
    }
    float u=__fmaf_rn(4.0f/3.0f,x+0.5f,-0.5f);
    float v=__fmaf_rn(4.0f/3.0f,y+0.5f,-0.5f);
    int sx=(int)u, sy=(int)v;
    u-=sx;
    v-=sy;
    int p=((frame*720+(4*y0)/3+sy)*1280+(4*x0)/3+sx)*3;
    #pragma unroll
    for (int c=0;c<3;c++) {
        float a=lerp_byte(rgb[p+c],rgb[p+3+c],u);
        float b=lerp_byte(rgb[p+3840+c],rgb[p+3843+c],u);
        out[dst+c]=__float2int_rn(lerp_byte(a,b,v));
    }
}
"""


def sample(rgb,kernel,frames=None,origin=None):
    if (not rgb.is_cuda or rgb.dtype!=torch.uint8 or not rgb.is_contiguous()
            or rgb.ndim!=4 or not 1<=len(rgb)<=76
            or rgb.shape[1:] not in ((720,1280,3),(540,960,3))):
        raise ValueError("Expected a calibrated display batch on the device")
    crop=frames is not None
    if crop:
        if (origin is None or frames.ndim!=1 or not 1<=len(frames)<=24
                or origin.shape!=(len(frames),2)
                or any(t.dtype!=torch.int64 or t.device!=rgb.device or not t.is_contiguous()
                       for t in (frames,origin))):
            raise ValueError("Contact indices and origins must be aligned on device")
        n,h,w=len(frames),384,384
    else:
        if origin is not None:
            raise ValueError("A full image cannot have a crop origin")
        if rgb.shape[1]==540:
            return rgb
        n,h,w=len(rgb),540,960
        frames=origin=rgb  # Unused pointer arguments for the full-frame specialization.
    out=torch.empty((n,h,w,3),dtype=rgb.dtype,device=rgb.device)
    kernel(grid=((w*h+255)//256,n,1),block=(256,1,1),
           args=[rgb,out,frames,origin,rgb.shape[2],len(rgb),int(crop)])
    return out


@lru_cache(maxsize=1)
def verified(device):
    if torch.version.hip:
        return None
    try:
        kernel=compile_kernel(device,_SOURCE,"player_grid")
        gen=torch.Generator(device=device).manual_seed(151218)
        ids=torch.tensor([1,0,1],device=device)
        origin=torch.tensor([[576,156],[0,0],[24,120]],device=device)
        for h,w in ((720,1280),(540,960)):
            rgb=torch.randint(256,(2,h,w,3),dtype=torch.uint8,device=device,generator=gen)
            if not torch.equal(sample(rgb,kernel),ops.rgb_at(rgb,540,960)):
                raise ValueError("Full PlayerNet grid differs from reference")
            size=384 if h==540 else 512
            windows=torch.stack((rgb[1,-size:,-size:],rgb[0,:size,:size],
                                 rgb[1,120*h//540:120*h//540+size,24*w//960:24*w//960+size]))
            if not torch.equal(sample(rgb,kernel,ids,origin),ops.rgb_at(windows,384,384)):
                raise ValueError("PlayerNet windows differ from reference")
        return kernel
    except (OSError,RuntimeError,TypeError,ImportError,AttributeError,ValueError) as exc:
        logging.getLogger("studio").warning("Using reference PlayerNet resize (%s)",type(exc).__name__)
        return None
