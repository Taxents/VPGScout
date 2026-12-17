"""Keep the reference detector's rounding while fusing its inference activations.

Only the unmodified heads built by trt_runtime.reference are eligible. A
convolution produces fresh channels-last storage and no residual branch
shares it. The half cast between normalization and SiLU is intentional.
"""
from functools import lru_cache

import torch
from torch import nn

from .kernels import compile_kernel

_SOURCE = r"""
__device__ __forceinline__ float unpack(unsigned short x) {
    float z;
    asm("cvt.f32.f16 %0, %1;" : "=f"(z) : "h"(x));
    return z;
}
__device__ __forceinline__ unsigned short pack(float x) {
    unsigned short z;
    asm("cvt.rn.f16.f32 %0, %1;" : "=h"(z) : "f"(x));
    return z;
}

extern "C" __global__ void pointwise(uint4* values, const float4* __restrict__ params,
                                     int blocks, int groups) {
    int i=blockDim.x*blockIdx.x+threadIdx.x;
    if (i>=blocks) return;
    uint4 row=values[i];
    unsigned short* elements=reinterpret_cast<unsigned short*>(&row);
    int base=(i%groups)*8;
    #pragma unroll
    for(int k=0;k<8;++k) {
        float4 p=params[base+k];
        float x=unpack(elements[k]);
        float t=unpack(pack(__fmaf_rn(p.x*(x-p.y),p.z,p.w)));
        elements[k]=pack(t/(1.f+expf(-t)));
    }
    values[i]=row;
}
"""


@lru_cache(maxsize=4)
def _kernel(device):
    return compile_kernel(device,_SOURCE,"pointwise")


def _sequence(module):
    if isinstance(module,nn.Sequential):
        for layer in module:
            yield from _sequence(layer)
    else:
        yield module


class Inference:
    """One CUDA stream owns the static weights and captured execution."""
    def __init__(self,model):
        seq=list(_sequence(model))
        if (model.training or len(seq)<4 or len(seq)%3!=1
                or not isinstance(seq[-1],nn.Conv2d)):
            raise ValueError("Not a reference head")
        self.layers=[]
        self.final=seq[-1]
        self.stream=torch.cuda.current_stream()
        self.activate=_kernel(self.stream.device)
        for k in range(0,len(seq)-1,3):
            conv,norm,act=seq[k:k+3]
            if (not isinstance(conv,nn.Conv2d) or not isinstance(norm,nn.BatchNorm2d)
                    or not isinstance(act,nn.SiLU) or norm.training or not norm.track_running_stats
                    or not norm.affine or conv.out_channels!=norm.num_features or norm.num_features%8
                    or conv.weight.device!=self.stream.device or conv.weight.dtype!=torch.half):
                raise ValueError("Incompatible reference block")
            stats=torch.stack((norm.weight.float(),norm.running_mean.float(),
                              torch.rsqrt(norm.running_var.float()+norm.eps),norm.bias.float()),1)
            self.layers.append((conv,stats.detach().contiguous()))

    def __call__(self,x):
        if (x.device!=self.stream.device or x.dtype!=torch.half or not torch.is_inference_mode_enabled()
                or x.ndim!=4 or not len(x) or torch.cuda.current_stream()!=self.stream):
            raise ValueError("The reference head requires inference on its owning stream")
        for conv,stats in self.layers:
            x=conv(x)
            blocks=x.numel()//8
            if (x.data_ptr()%16 or not x.is_contiguous(memory_format=torch.channels_last)
                    or x.shape[1]!=len(stats) or not 0<blocks<(1<<31)):
                raise RuntimeError("Unexpected activation memory layout")
            self.activate(grid=((blocks+255)//256,1,1),block=(256,1,1),
                          args=[x,stats,blocks,len(stats)//8])
        return self.final(x)
