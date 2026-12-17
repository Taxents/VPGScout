"""Lossless pitch-marking extraction on the trained 960x540 sample grid.

The morphological opening uses the same FP32 greys and valid border as
ops.marking_mask. One warp writes 32 mask values in x order. OpenCV still
receives the original uncompressed byte image with the same row origin.
"""
from functools import lru_cache
import logging

import numpy as np
import torch

from . import ops
from .kernels import compile_kernel


_SOURCE = r"""
extern "C" __global__ void pitch_bits(
    const unsigned char* __restrict__ rgb, unsigned int* __restrict__ out) {
    // All reads have an eight pixel halo. Y is restricted to the rows of
    // the original mask. Exclude out-of-frame X from the opening operator.
    const int tx = threadIdx.x;
    const int left = blockIdx.x * 64;
    const int top = blockIdx.y * 8 + 43;
    const int z = blockIdx.z;
    const unsigned char* frame = rgb + z * 960 * 540 * 3;
    __shared__ float lum[24][80], small[24][72], min9[16][72], large[16][64];
    for (int i=tx; i<24*80; i+=256) {
        const int x = left+i%80-8, y = top+i/80-8;
        float g=1024.f;
        if (x>=0 && x<960) {
            const unsigned char* p = frame+(y*960+x)*3;
            g = .299f*p[0]+.587f*p[1]+.114f*p[2];
        }
        lum[i/80][i%80] = g;
    }
    __syncthreads();
    for (int i=tx; i<24*72; i+=256) {
        const int x = i%72, y = i/72;
        float g = lum[y][x];
        #pragma unroll
        for (int k=1; k<9; k++) g=fminf(g,lum[y][x+k]);
        small[y][x]=g;
    }
    __syncthreads();
    for (int i=tx; i<16*72; i+=256) {
        const int x=i%72, y=i/72;
        float g=small[y][x];
        #pragma unroll
        for (int k=1; k<9; k++) g=fminf(g,small[y+k][x]);
        min9[y][x] = (left+x<4 || left+x>=964) ? -1.f : g;
    }
    __syncthreads();
    for (int i=tx; i<16*64; i+=256) {
        const int x=i%64, y=i/64;
        float g=min9[y][x];
        #pragma unroll
        for (int k=1; k<9; k++) g=fmaxf(g,min9[y][x+k]);
        large[y][x]=g;
    }
    __syncthreads();
    #pragma unroll
    for (int i=tx; i<8*64; i+=256) {
        const int x=i%64, y=i/64;
        const int u=left+x, v=top+y;
        float opened=large[y][x];
        #pragma unroll
        for (int k=1; k<9; k++) opened=fmaxf(opened,large[y+k][x]);
        float g=lum[y+8][x+8];
        bool ok = g-opened>=24.f && g>108.f && frame[(v*960+u)*3]>78 &&
                  !(v>=421 && u>=384 && u<576) && !(v<97 && u<192);
        unsigned int bits=__ballot_sync(0xffffffffu,ok);
        if ((x&31)==0 && v<470) out[(z*427+v-43)*30+u/32]=bits;
    }
}
"""


def packed(frames, kernel):
    if (frames.shape[1:]!=(540,960,3) or frames.dtype!=torch.uint8 or not frames.is_cuda
            or not 1<=len(frames)<=12):
        raise ValueError("Expected 1..12 RGB samples on the 540p grid")
    out=torch.empty((len(frames),427,30),dtype=torch.int32,device=frames.device)
    kernel(grid=(15,54,len(frames)),block=(256,1,1),args=[frames.contiguous(),out])
    return out


def unpack(masks):
    if (masks.dtype!=np.int32 or masks.ndim!=3 or masks.shape[1:]!=(427,30)
            or not masks.flags.c_contiguous):
        raise ValueError("Invalid packed marking mask")
    out=np.zeros((len(masks),540,960),np.uint8)
    out[:,43:470]=np.unpackbits(masks.view(np.uint8),axis=-1,bitorder="little")*255
    return out


@lru_cache(maxsize=1)
def verified(device):
    if torch.version.hip:
        return None
    try:
        kernel=compile_kernel(device,_SOURCE,"pitch_bits")
    except (OSError,RuntimeError,TypeError,ImportError,AttributeError,ValueError) as exc:
        logging.getLogger("studio").info("PyTorch marking mask (%s)",type(exc).__name__)
        return None
    g=torch.Generator(device=device).manual_seed(1514)
    t=torch.randint(0,256,(3,540,960,3),dtype=torch.uint8,device=device,generator=g)
    t[1]=100
    t[1,44:470:7,::7]=124
    t[2,:,:12]=0
    t[2,:,0]=255
    if not np.array_equal(unpack(packed(t,kernel).cpu().numpy()),ops.marking_mask(t).cpu().numpy()):
        logging.getLogger("studio").warning("Marking mask failed pixel parity")
        return None
    return kernel
