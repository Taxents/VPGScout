"""Copy one packed batch of detector measurements onto a dedicated stream.

This module transports tensor bits without conversion. It never uses the
decoded images, converts logits to another precision or reorders observations.
The host owns the returned arrays through their original pinned allocations.
"""
from __future__ import annotations

import torch


class Readout:
    def __init__(self, stream, *tensors):
        if not tensors or any(x.ndim == 0 or x.device!=tensors[0].device for x in tensors):
            raise ValueError("Expected one device and a collection of non-scalar detector arrays")
        if tensors[0].is_cuda != (stream is not None):
            raise ValueError("A CUDA readout needs an explicit copy stream")
        self.info=[]
        self.ready=None
        parts=[]
        start=0
        for x in tensors:
            if x.dtype not in (torch.float32,torch.int16,torch.int32,torch.uint8,torch.float16):
                raise ValueError("Unexpected detector data type")
            pad=(-start)%x.element_size()
            if pad:
                parts.append(torch.zeros(pad,device=x.device,dtype=torch.uint8))
                start+=pad
            y=x.contiguous().view(torch.uint8).reshape(-1)
            parts.append(y)
            self.info.append((start,len(y),x.dtype,x.shape))
            start+=len(y)
        packed=torch.cat(parts)
        if stream is None:
            self.data=packed
        else:
            source=torch.cuda.current_stream(packed.device)
            if source.device!=stream.device or not stream.cuda_stream or stream==source:
                raise ValueError("An independent copy stream on the producer device is required")
            self.data=torch.empty(start,dtype=torch.uint8,device="cpu",pin_memory=True)
            stream.wait_stream(source)
            with torch.cuda.stream(stream):
                self.data.copy_(packed,non_blocking=True)
                packed.record_stream(stream)
                self.ready=stream.record_event()

    def arrays(self):
        if self.ready is not None:
            self.ready.synchronize()
            self.ready=None
        return tuple(self.data.narrow(0,start,n).view(dtype).reshape(shape).numpy()
                     for start,n,dtype,shape in self.info)
