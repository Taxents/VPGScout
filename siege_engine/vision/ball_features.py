"""Gather and normalize the three true exposures directly into a detector input.

The optional kernel is compiled from this local constant. It uses no source
metadata as code. Older torch builds fall back to the same PyTorch operations
used by the training and parity tools. No detector, peak or clock is skipped.
"""
from functools import lru_cache
import logging

import torch

from . import ops
from .kernels import compile_kernel


class GraphFrames:
    """Bind the current owned batch to a fixed CUDA graph input.

    The producer owns the complete seven-exposure windows. The graph only
    reads them on its own stream. Refresh one device address instead of
    copying every source pixel before launching both gather kernels.
    """
    def __init__(self, rgb):
        if (not rgb.is_cuda or rgb.dtype!=torch.uint8 or not rgb.is_contiguous()
                or rgb.ndim!=4 or not 7<=len(rgb)<=80 or rgb.shape[-1]!=3
                or rgb.shape[1:3] not in ((540,960),(720,1280))):
            raise ValueError("Expected an owned CUDA RGB batch")
        self.shape=rgb.shape
        self.device=rgb.device
        self.stream=torch.cuda.current_stream(rgb.device)
        if not self.stream.cuda_stream:
            raise ValueError("A graph batch needs the owning explicit stream")
        host=torch.empty((1,),dtype=torch.int64,pin_memory=True)
        host.fill_(rgb.data_ptr())
        self.address=host.to(rgb.device,non_blocking=True)
        # A future reuse must follow all graph launches on this stream,
        # including when the storage originated on the decoder stream.
        rgb.record_stream(self.stream)
        self.owner=rgb

    def view(self,address):
        """Address tensor is supplied internally by the graph's input copy."""
        from copy import copy
        if (address.dtype!=torch.int64 or address.device!=self.device or address.shape!=(1,)
                or not address.is_contiguous()):
            raise ValueError("Invalid graph binding")
        result=copy(self)
        result.address=address
        return result


_SOURCE = r"""
__device__ __forceinline__ unsigned short norm16(int value) {
    float scaled = value * (1.0f / 64.0f);
    unsigned short bits;
    asm("cvt.rn.f16.f32 %0,%1;" : "=h"(bits) : "f"(scaled));
    return bits;
}
__device__ __forceinline__ int grey(const unsigned char *p) {
    // Keep the three separate FP32 products and round ties to even.
    return __float2int_rn(.299f*p[0] + .587f*p[1] + .114f*p[2]);
}
extern "C" __global__ void assemble(
    const unsigned char* __restrict__ data, const long long* __restrict__ time,
    const long long* __restrict__ origins, unsigned short* __restrict__ out,
    int rows, int height, int width, int side, int motion, int indirect) {
    const unsigned char* rgb = indirect ? *reinterpret_cast<const unsigned char* const*>(data) : data;
    int i = blockIdx.x * blockDim.x + threadIdx.x;
    int n = blockIdx.y;
    int area = height*width;
    int pixels = side ? side*side : area;
    if (i >= pixels) return;
    int k = (int)time[n];
    int x = side ? (int)origins[2*n] : 0;
    int y = side ? (int)origins[2*n+1] : 0;
    if (k < 3 || k+3 >= rows || x<0 || y<0 || x+side>width || y+side>height) {
        for(int c=0;c<(motion ? 5 : 3);++c)
            out[(n*(motion ? 5 : 3)+c)*pixels+i] = 0;
        return;
    }
    int src = side ? (y + i/side)*width + x + i%side : i;
    const unsigned char *p = rgb + 3*(k*area+src);
    unsigned short *z = out + (n*(motion ? 5 : 3))*pixels+i;
    z[0]        = norm16((int)p[2]-112);
    z[pixels]   = norm16((int)p[1]-112);
    z[2*pixels] = norm16((int)p[0]-112);
    if (motion) {
        int c = grey(p);
        z[3*pixels] = norm16(abs(grey(p-9*area)-c)-16);
        z[4*pixels] = norm16(abs(grey(p+9*area)-c)-16);
    }
}
"""


def _assemble(kernel, rgb, centres, motion, origin=None):
    rows,h,w,channels = rgb.shape
    indirect=isinstance(rgb,GraphFrames)
    if indirect and rgb.stream!=torch.cuda.current_stream(rgb.device):
        raise ValueError("Graph input changed streams")
    if ((not indirect and (not rgb.is_cuda or rgb.dtype != torch.uint8 or not rgb.is_contiguous()))
            or channels != 3 or (h,w) not in ((540,960),(720,1280))
            or not 7 <= rows <= 80 or not 1 <= len(centres) <= 64
            or centres.dtype != torch.int64 or centres.device != rgb.device or centres.ndim != 1
            or (origin is not None and (origin.device != rgb.device or origin.dtype != torch.int64
                                        or origin.shape != (len(centres),2)))):
        raise ValueError("Invalid temporal ball input")
    side = 160 if origin is not None else 0
    centres = centres.contiguous()
    size = (side,side) if side else (h,w)
    # Only the internal 5*t+10 clock and clamped two-pixel crop origins
    # reach this routine. Their bounds are also checked in the kernel.
    out = torch.empty((len(centres),5 if motion else 3,*size),device=rgb.device,dtype=torch.half)
    kernel(grid=((size[0]*size[1]+255)//256,len(centres),1), block=(256,1,1),
           args=[rgb.address if indirect else rgb,centres,origin.contiguous() if side else centres,out,
                 rows,h,w,side,int(motion),int(indirect)])
    return out


@lru_cache(maxsize=1)
def verified_kernel(device):
    """Require bit-identical input planes on this device before first use."""
    if torch.version.hip:
        return None
    try:
        kernel = compile_kernel(device,_SOURCE,"assemble")
    except (OSError, RuntimeError, TypeError, ImportError, AttributeError, ValueError) as exc:
        logging.getLogger("studio").info("PyTorch ball features (%s)", type(exc).__name__)
        return None
    generator = torch.Generator(device=device).manual_seed(76512)
    for h,w in ((540,960),(720,1280)):
        sample = torch.randint(0,256,(8,h,w,3),device=device,dtype=torch.uint8,generator=generator)
        t = torch.tensor([3,4],device=device)
        delta = torch.tensor([-3,0,3],device=device)
        bounds = torch.tensor([[0,0],[w-160,h-160]],device=device)
        for origin in (None,bounds):
            batch = sample[t[:,None]+delta]
            if origin is not None:
                batch = torch.stack((batch[0,:,:160,:160],batch[1,:,-160:,-160:]))
            for motion in (False,True):
                expected = ops.ball_input(batch,torch.half,motion)
                actual = _assemble(kernel,sample,t,motion,origin)
                if not torch.equal(expected,actual):
                    logging.getLogger("studio").warning("Ball preprocessing parity failed")
                    return None
    return kernel


def features(rgb, times, dtype, motion, kernel, anchors=None):
    """Return NCHW features and, for local inputs, aligned even crop origins."""
    if kernel is not None:
        origin = ops.crop_origins(rgb,anchors) if anchors is not None else None
        return _assemble(kernel,rgb,times,motion,origin), origin
    delta = torch.arange(-3,4,3,device=rgb.device)
    indices = times[:,None]+delta
    batch,origin = ((rgb[indices],None) if anchors is None else ops.crop_windows(rgb,anchors,indices))
    return ops.ball_input(batch,dtype,motion), origin
