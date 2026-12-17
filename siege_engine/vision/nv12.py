"""Owned CUDA RGB from the original NV12 planes, using the source colour matrix."""
from __future__ import annotations

from functools import lru_cache

import av
import numpy as np
import torch

from .kernels import compile_kernel


def matrix(src):
    """Reject unsupported transfer ranges and formats before binding a kernel."""
    with av.open(str(src.path),options={"protocol_whitelist":"file"}) as c:
        v=c.streams[src.stream].codec_context
        if (v.pix_fmt!="yuv420p" or v.color_range not in (0,1) or src.width%2 or src.height%2):
            raise ValueError("This reader requires limited-range 8-bit 4:2:0")
        if v.colorspace in (1,2):
            return int(v.colorspace)
        raise ValueError("This reader requires a verified display matrix")


def coefficients(space):
    # SDK 3 applies a limited-range 709 matrix to unspecified HD input.
    # Match the single-precision coefficient stages of the RGB feeder,
    # including truncation after conversion. Rounding just the final
    # double-precision result can flip a pixel at an integer boundary.
    if space not in (1,2):
        raise ValueError("Unknown colour matrix")
    red,green,blue=np.float32([.2126,.7152,.0722])
    scale=np.float32(255./224)
    def chroma(channel):
        return -2*channel*((1-channel)/green)*scale
    return (255./219,2*(1-.2126)*255./224,chroma(blue),chroma(red),2*(1-.0722)*255./224)


_SOURCE = r"""
__device__ __forceinline__ unsigned char clamp8(float value) {
    return (unsigned char)min(255,max(0,__float2int_rz(value)));
}
extern "C" __global__ void from_nv12(
        const unsigned char* __restrict__ input,
        unsigned char* __restrict__ out, int h, int w, int stride) {
    int i=blockIdx.x * blockDim.x + threadIdx.x;
    if (i>=h*w/4) return;
    int x=(i%(w/2))*2, y=(i/(w/2))*2;
    #if defined(INDIRECT)
    const unsigned long long *ptrs=reinterpret_cast<const unsigned long long *>(input);
    input=reinterpret_cast<const unsigned char *>(ptrs[2*blockIdx.y]);
    out=reinterpret_cast<unsigned char *>(ptrs[2*blockIdx.y+1]);
    int at=0, dest=y*w+x;
    #else
    int at=blockIdx.y*stride*(h+h/2);
    int dest=(blockIdx.y*h+y)*w+x;
    #endif
    int uv=at+(h+y/2)*stride+x;
    float u=((int)input[uv])-128, v=((int)input[uv+1])-128;
    #pragma unroll
    for (int j=0;j<4;j++) {
        float yval=((int)input[at+(y+j/2)*stride+x+j%2])-16;
        float l=yval*CY;
        int idx=3*(dest+(j/2)*w+j%2);
        out[idx]=clamp8(l+CRV*v);
        out[idx+1]=clamp8(__fmaf_rn(CGV,v,__fmaf_rn(CY,yval,CGU*u)));
        out[idx+2]=clamp8(l+CBU*u);
    }
}
"""


@lru_cache(maxsize=8)
def kernel(device,space,scatter=False):
    coeff=coefficients(space)
    source="".join(f"#define {key} ({value:.12f}f)\n"
                   for key,value in zip(("CY","CRV","CGU","CGV","CBU"),coeff,strict=True))
    if scatter:
        source+="#define INDIRECT 1\n"
    return compile_kernel(device,source+_SOURCE,"from_nv12")


def scatter_rgb(planes,outputs,space):
    """Convert one SDK surface batch into the final owned display storage.

    The producer synchronizes before requesting recycled SDK frames. Both
    tables contain only addresses of checked tensors in this CUDA context.
    No addresses or executable parameters are accepted from a recording.
    """
    if not 0<len(planes)<=64 or len(planes)!=len(outputs):
        raise ValueError("Invalid native frame batch size")
    first=planes[0]
    if not first.is_cuda or first.ndim!=2:
        raise ValueError("Expected NV12 device surfaces")
    rows,w=first.shape
    h=rows//3*2
    stride=first.stride(0)
    if (rows%3 or w%2 or not 0<h<=4320 or not 0<w<=8192 or not w<=stride<=16384
            or first.device!=torch.cuda.current_stream().device):
        raise ValueError("Unsupported native surface geometry")
    addresses=[]
    ranges=[]
    for raw,dest in zip(planes,outputs,strict=True):
        if (raw.shape!=first.shape or raw.stride()!=(stride,1) or dest.shape!=(h,w,3)
                or not dest.is_contiguous() or raw.device!=first.device or dest.device!=first.device
                or raw.dtype!=torch.uint8 or dest.dtype!=torch.uint8):
            raise ValueError("Invalid native display buffers")
        src,tar=raw.data_ptr(),dest.data_ptr()
        addresses.extend((src,tar))
        ranges.extend(((src,src+(rows-1)*stride+w),(tar,tar+dest.numel())))
    ranges.sort()
    if any(stop>at for (_,stop),(at,_) in zip(ranges,ranges[1:])):
        raise ValueError("Overlapping native display buffers")
    pinned=torch.tensor(addresses,dtype=torch.int64,pin_memory=True,device="cpu")
    pointers=pinned.to(first.device,non_blocking=True)
    kernel(first.device,space,True)(grid=((h*w//4+255)//256,len(planes),1),block=(256,1,1),
                                    args=[pointers,outputs[0],h,w,stride])


def rgb(nv,space):
    if (not nv.is_cuda or nv.dtype!=torch.uint8 or nv.ndim not in (2,3) or nv.stride(-1)!=1
            or nv.shape[-2]%3 or nv.shape[-1]%2 or nv.stride(-2)<nv.shape[-1]):
        raise ValueError("Expected NV12 device planes")
    rows=1 if nv.ndim==2 else nv.shape[0]
    h,w=nv.shape[-2]//3*2,nv.shape[-1]
    if (not 0<h<=4320 or not 0<w<=8192 or not 0<rows<=64 or nv.stride(-2)>16384
            or rows*h*w*3>=1<<31 or rows*nv.stride(-2)*(h+h//2)>=1<<31
            or (rows>1 and nv.stride(0)!=(h+h//2)*nv.stride(-2))):
        raise ValueError("Unsupported NV12 surface geometry")
    shape=(h,w,3) if nv.ndim==2 else (rows,h,w,3)
    output=torch.empty(shape,device=nv.device,dtype=torch.uint8)
    kernel(nv.device,space)(grid=((h*w//4+255)//256,rows,1),block=(256,1,1),
                            args=[nv,output,h,w,nv.stride(-2)])
    return output


class Upload:
    """Bound pinned host memory and protect it until each DMA has completed."""
    def __init__(self,src,space,capacity=3):
        if not (1<=capacity<=8):
            raise ValueError("Bad CPU feeder capacity")
        self.space=space
        self.host=torch.empty((capacity,src.height*3//2,src.width),dtype=torch.uint8,pin_memory=True)
        self.arrays=self.host.numpy()
        self.pending=[None]*capacity
        self.cursor=0
        self.stream=torch.cuda.current_stream()
        if not self.stream.cuda_stream:
            raise ValueError("CPU upload requires a dedicated CUDA stream")

    def __call__(self,raw):
        if raw.shape!=self.arrays.shape[1:] or raw.dtype!=self.arrays.dtype:
            raise ValueError("CPU decoder returned unexpected planes")
        k=self.cursor
        self.cursor=(k+1)%len(self.host)
        if self.pending[k] is not None:
            self.pending[k].synchronize()
        self.arrays[k]=raw
        device=self.host[k].to(self.stream.device,non_blocking=True)
        self.pending[k]=self.stream.record_event()
        return rgb(device,self.space)

    def close(self):
        for event in self.pending:
            if event is not None:
                event.synchronize()
