"""Private CUDA localization path. Preserve the three existing text geometries.

Each body needs at most one patch per sensor. Transfer only the retained BGR
tiles, keep the same OpenCV glyph tests, and restore the original deterministic
frame/body order after the device's parallel compaction.
"""
from __future__ import annotations

from functools import lru_cache
import struct
import time

import numpy as np
import torch

from .kernels import compile_kernel
from .head_components import SOURCE as COMPONENTS


_SHAPES = ((66,172), (27,171), (104,220))
_HEADER = struct.Struct("<iiiifffi")

_SOURCE = r"""
using u8 = unsigned char;
using i64 = long long;

// Use the centre of each canonical pixel, as in the unfused sampler.
__device__ __forceinline__ int pixel(int x, int y, int w, int h, int W, int H) {
    int u = ((2*x+1)*w)/(2*W);
    int v = ((2*y+1)*h)/(2*H);
    return 3*(v*w+u);
}

__device__ __forceinline__ int white(const u8* p, int rb, int g) {
    return p[0]>=rb && p[1]>=g && p[2]>=rb;
}

""" + COMPONENTS + r"""
extern "C" __global__ void head_tiles(
    const u8* __restrict__ rgb, const float* __restrict__ players,
    const float* __restrict__ marks, const i64* __restrict__ frames,
    u8* __restrict__ buffer, int* __restrict__ used,
    int width, int height, int slots, int has_marks, int capacity, int components) {
    const int id=blockIdx.x, row=id/slots, mode=blockIdx.y, lane=threadIdx.x;
    const i64* frame=frames+4*row;
    if (!frame[0]) return;
    const float* p=players+7*id;
    const u8* src=rgb+row*width*height*3;
    int w=width, h=height, W=1280, H=720;
    int left, top, rows, cols;
    float a, b, c;
    __shared__ Components scratch;
    u8* ink=scratch.mask;
    u8* sums=scratch.mask+57*82;
    __shared__ int offset;
    if (mode==0) {
        if (!(p[3]>.39f)) return;
        a=p[0]; b=p[1]; c=p[2];
        left=min(1108,max(0,__float2int_rn(a*(4.f/3.f)-86.f)));
        top=min(654,max(0,__float2int_rn((b-c)*(4.f/3.f)-64.f)));
        rows=66; cols=172;
        for (int k=lane;k<57*82;k+=blockDim.x) {
            int u=pixel(left+k%82,top+k/82,w,h,W,H);
            ink[k]=white(src+u,140,165);
        }
        __syncthreads();
        for (int k=lane;k<57*75;k+=blockDim.x) {
            int base=k+k/75*7;
            int n=0;
            #pragma unroll
            for (int j=0;j<8;++j) n+=ink[base+j];
            sums[k]=n;
        }
        __syncthreads();
        bool hit=false;
        for (int k=lane;k<43*75;k+=blockDim.x) {
            int n=0;
            #pragma unroll
            for (int j=0;j<15;++j) n+=sums[k+75*j];
            hit|=n>=43;
        }
        if (!__syncthreads_or(hit)) return;
    } else if (mode==1) {
        if (!has_marks) return;
        const float* m=marks+7*id;
        if (!(m[3]>=.64f)) return;
        a=m[0]; b=m[1]; c=m[2];
        int x=__float2int_rn((4.f*a)*(1.f/3.f));
        int y=__float2int_rn((4.f*b)*(1.f/3.f));
        if (x<85 || x>=1194 || y<28 || y>667) return;
        left=x-85; top=y-26; rows=27; cols=171;
        int n=0;
        for (int k=0;k<13*25;k+=blockDim.x) {
            int u=k+lane;
            int v=0;
            if (u<13*25) v=white(src+pixel(x+u%25-12,y+u/25-18,w,h,W,H),132,157);
            n+=__syncthreads_count(v);
        }
        if (n<14) return;
    } else {
        if (!frame[1] || !(p[3]>=.48f && p[2]>=14.f && p[2]<=90.f)) return;
        int x=__float2int_rn(2.f*p[0]), y=__float2int_rn(2.f*p[1]-2.f*p[2]);
        if (x<110 || x>=1810 || y<104 || y>=1079) return;
        src=reinterpret_cast<const u8*>(frame[1]);
        h=(int)frame[2]; w=(int)frame[3]; W=1920; H=1080;
        left=x-110; top=y-104; rows=104; cols=220;
        a=x; b=y; c=0;
        int n=0;
        if (lane<78) {
            for (int k=0;k<44;++k) {
                int i=pixel(x+k-22,y+lane-96,w,h,W,H);
                n+=white(src+i,140,165);
            }
        }
        int occupied=__syncthreads_count(n>=6);
        int dense=__syncthreads_or(n>=9);
        if (!dense || occupied<4) return;
    }
    if (components && mode!=1 && !possible(scratch,src,w,h,W,H,left,top,cols,rows,mode==2)) return;
    int size=32+((rows*cols*3+3)&~3);
    if (!lane) {
        offset=atomicAdd(used,size);
        if (offset+size<=capacity) {
            int* info=reinterpret_cast<int*>(buffer+offset);
            info[0]=mode; info[1]=id; info[2]=left; info[3]=top;
            info[4]=__float_as_int(a); info[5]=__float_as_int(b);
            info[6]=__float_as_int(c); info[7]=size;
        }
    }
    __syncthreads();
    if (offset+size>capacity) return;
    u8* dst=buffer+offset+32;
    for (int k=lane;k<rows*cols;k+=blockDim.x) {
        int i=pixel(left+k%cols,top+k/cols,w,h,W,H);
        dst[3*k]=src[i+2]; dst[3*k+1]=src[i+1]; dst[3*k+2]=src[i];
    }
}
"""


@lru_cache(maxsize=2)
def _kernel(device):
    return compile_kernel(device, _SOURCE, "head_tiles")


def unpack(buffer, count):
    """Check that the packed tiles cannot address a different row or body."""
    records = {}
    pos = 0
    while pos < len(buffer):
        mode, i, left, top, a, b, c, size = _HEADER.unpack_from(buffer,pos)
        if not (0 <= mode < 3 and 0 <= i < count) or (mode,i) in records:
            raise ValueError("Invalid head tile routing")
        height,width = _SHAPES[mode]
        length = height*width*3
        if size != _HEADER.size + ((length+3)&~3) or pos+size > len(buffer):
            raise ValueError("Truncated head tile")
        pixels = np.frombuffer(buffer, np.uint8, length, pos+_HEADER.size).reshape(height,width,3)
        records[mode,i] = (left,top,a,b,c,pixels)
        pos += size
    return [(kind,idx,*records[kind,idx]) for kind,idx in sorted(records)]


def _frames(ticks, native, device):
    table = torch.zeros((len(ticks),4),dtype=torch.int64,pin_memory=True)
    view = table.numpy()
    for i, t in enumerate(ticks):
        if int(t)%2:
            continue
        if native is None:
            view[i,0] = 1
        elif int(t) in native:
            image = native[int(t)]
            if (image.device != device or image.dtype != torch.uint8 or not image.is_contiguous()
                    or image.ndim != 3 or image.shape[-1] != 3 or min(image.shape[:2]) < 1
                    or max(image.shape[:2]) > 8192):
                raise ValueError("Expected bounded native RGB on the extraction device")
            view[i] = 1, image.data_ptr(), image.shape[0], image.shape[1]
    return table.to(device,non_blocking=True)


class HeadTiles:
    def __init__(self, *, components=True):
        self.components = bool(components)
        self.payload = None
        self.retries = 0
        self.stream = None
        self.work_s = 0.
        self.calls = 0
        self.pending = None
        self.transferred = 0

    def submit(self, worker, rgb, players, ticks, marks, native):
        """Fence the borrowed camera exposures before using a separate stream.

        The reader's single worker owns this stream and its packing buffer.
        Frames stay referenced until the compact payload has reached the CPU.
        Neither downstream inference nor the decoding stream waits on it.
        """
        if self.stream is None:
            self.stream = torch.cuda.Stream(device=rgb.device)
        if rgb.device != self.stream.device:
            raise ValueError("A head reader cannot move between devices")
        ready = torch.cuda.current_stream(rgb.device).record_event()
        for tensor in (rgb, players, marks, *(native or {}).values()):
            if tensor is not None:
                tensor.record_stream(self.stream)
        return worker.submit(self._scheduled, ready, rgb, players, ticks.copy(), marks, native)

    @torch.inference_mode()
    def _scheduled(self, ready, *inputs):
        begin = time.perf_counter()
        with torch.cuda.stream(self.stream):
            self.stream.wait_event(ready)
            samples = self.samples(*inputs)
        self.work_s += time.perf_counter() - begin
        self.calls += 1
        return samples

    def _pack(self, rgb, players, ticks, marks, native):
        if self.pending is not None:
            raise RuntimeError("A previous head readout is still pending")
        device = rgb.device
        n,h,w,channels = rgb.shape
        slots = players.shape[1]
        if (not rgb.is_cuda or rgb.dtype != torch.uint8 or channels != 3 or not 1<=n<=12
                or not 1<=slots<=32 or len(ticks)!=n or h<1 or w<1 or h>720 or w>1280 or
                any(q.shape!=(n,slots,7) or q.dtype!=torch.float32 or q.device!=device
                    for q in (players,marks) if q is not None)):
            raise ValueError("Expected a live CUDA extraction batch")
        kernel = _kernel(device)
        pointers = _frames(ticks,native,device)
        if self.payload is None:
            self.payload = torch.empty(2<<20,dtype=torch.uint8,device=device)
        count = torch.zeros(1,dtype=torch.int32,device=device)
        data = (rgb.contiguous(),players.contiguous(),(marks if marks is not None else players).contiguous())
        kinds = 3 if native is not None else 2 if marks is not None else 1
        def launch():
            kernel(grid=(n*slots,kinds,1),block=(128,1,1),
                   args=[*data,pointers,self.payload,count,w,h,slots,int(marks is not None),len(self.payload),
                         int(self.components)])
        launch()
        return count, launch

    def _grow(self, size, total):
        if not 0<size<=total*sum(36+3*a*b for a,b in _SHAPES):
            raise RuntimeError("Invalid CUDA head-patch length")
        self.retries += 1
        self.payload = self.payload.new_empty((size,))

    def tiles(self, rgb, players, ticks, marks, native):
        count, launch = self._pack(rgb, players, ticks, marks, native)
        total = len(ticks)*players.shape[1]
        for attempt in range(2):
            size = int(count.item())
            if 0<=size<=len(self.payload):
                # Synchronization here also fences every retained native pointer.
                return unpack(self.payload[:size].cpu().numpy(),total)
            if attempt:
                break
            self._grow(size, total)
            count.zero_()
            launch()
        raise RuntimeError("Inconsistent CUDA head-patch pass")

    def stage(self, rgb, players, ticks, marks=None, native=None):
        """Enqueue localization before BallNet on the same inference stream.

        Only the length crosses here. The exact byte range is copied after
        the detector is enqueued, without waiting on the detector. Retain
        all borrowed native surfaces in case a crowded crop needs a retry.
        """
        if self.stream is None:
            self.stream = torch.cuda.Stream(device=rgb.device)
        producer = torch.cuda.current_stream(rgb.device)
        if producer==self.stream or producer.device!=self.stream.device:
            raise ValueError("A separate head copy stream on the producer device is required")
        count, launch = self._pack(rgb, players, ticks, marks, native)
        length = torch.empty(1, dtype=torch.int32, pin_memory=True)
        length.copy_(count, non_blocking=True)
        self.pending = (producer, producer.record_event(), length, count, launch,
                        ticks.copy(), players.shape[1], native)

    def collect(self):
        if self.pending is None:
            raise RuntimeError("No staged head readout")
        producer, ready, length, count, launch, ticks, slots, native = self.pending
        if torch.cuda.current_stream(producer.device)!=producer:
            raise RuntimeError("Head readout changed producer stream")
        begin = time.perf_counter()
        ready.synchronize()
        size = int(length.item())
        total = len(ticks)*slots
        if not 0<=size<=len(self.payload):
            self._grow(size, total)
            count.zero_()
            launch()
            if int(count.item())!=size:
                raise RuntimeError("Inconsistent CUDA head-patch pass")
        # ready also fences the compact bytes. Complete the D2H copy before
        # returning the device buffer to its sole producer.
        with torch.cuda.stream(self.stream):
            packet = self.payload[:size].cpu().numpy()
        self.pending = None
        self.transferred += size
        self.calls += 1
        self.work_s += time.perf_counter()-begin
        return self._localize(unpack(packet,total),ticks,slots,native is not None)

    def samples(self, rgb, players, ticks, marks=None, native=None):
        return self._localize(self.tiles(rgb,players,ticks,marks,native),
                              ticks,players.shape[1],native is not None)

    @staticmethod
    def _localize(tiles, ticks, slots, has_native):
        from .name_reader import glyphs, shirt_line, merge_shirts
        from siege_ai_v2.scouting_caption import aligned_caption
        emitted = [set(),set()]
        regular, higher = [], []
        for mode, i, x, y, a, b, c, image in tiles:
            t = int(ticks[i//slots])
            if mode == 0:
                for u,v,crop in glyphs(image,x,y):
                    if abs(a-u)>14 or not 6<b-c-v<45 or (t,u,v) in emitted[0]:
                        continue
                    emitted[0].add((t,u,v))
                    regular.append(((t,u,v,"badge",0),crop))
            elif mode == 1:
                if (t,a,b) in emitted[1]:
                    continue
                emitted[1].add((t,a,b))
                match = aligned_caption(image)
                if match is not None:
                    kind,crop = match
                    regular.append(((t,a,b-10,kind,int(c)),crop))
            else:
                match = shirt_line(image)
                if match is not None:
                    u,v,crop = match
                    higher.append(((t,(x+u)/2,(y+v)/2,"caption",0),crop))
        return merge_shirts(regular,higher) if has_native else regular
