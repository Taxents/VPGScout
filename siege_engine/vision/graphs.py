"""Replay fixed full batches on the extractor's inference stream.

Each captured branch owns separate immutable TensorRT contexts. A partial
batch, a different appearance, or a change of input geometry always runs on
the ordinary dynamic contexts. Keep input, output and model storage alive for
the lifetime of a graph. No host checks or dynamic selections are captured.
"""
from __future__ import annotations

import torch


class Branch:
    def __init__(self, models, tensors, *, pool=None):
        self.signature=self.key(models,tensors)
        self.stream=torch.cuda.current_stream()
        self.pool=pool
        if not self.stream.cuda_stream:
            raise RuntimeError("Graph capture needs the owning non-default stream")
        # A later dynamic call changes input addresses, dimensions and
        # activation buffers. Never share that state with a captured graph.
        self.models=tuple(m.isolated() for m in models)
        self.inputs=tuple(torch.empty_like(x,memory_format=torch.contiguous_format) for x in tensors)
        self.graph=None
        self.outputs=()
        self.warm=0
        self.checks=0
        self.replays=0
        self.reason=None

    @staticmethod
    def key(models,tensors):
        return (tuple((m.name,m.backend) for m in models),
                tuple((tuple(v.shape),v.dtype,v.device) for v in tensors))

    def capture(self,fn):
        graph=torch.cuda.CUDAGraph()
        # The decoder runs on its own explicit stream and does not touch
        # these model contexts, graph-private tensors or allocations.
        graph.capture_begin(pool=self.pool,capture_error_mode="thread_local")
        try:
            outputs=fn(*self.models,*self.inputs)
        finally:
            graph.capture_end()
        self.outputs=outputs
        self.graph=graph

    def run(self,fn,models,tensors):
        if self.reason or self.key(models,tensors)!=self.signature:
            return fn(*models,*tensors)
        if torch.cuda.current_stream()!=self.stream:
            raise RuntimeError("A captured detector cannot move between inference streams")
        for dst,src in zip(self.inputs,tensors,strict=True):
            dst.copy_(src)
        if self.warm<3:
            # Warm the fixed shape and flush any deferred TensorRT shape
            # updates. These outputs are compared with the current reader.
            actual=fn(*self.models,*self.inputs)
            self.warm+=1
        else:
            if self.graph is None:
                try:
                    self.capture(fn)
                except RuntimeError as err:
                    msg=str(err).lower()
                    if ("captur" not in msg or torch.cuda.is_current_stream_capturing()
                            or "out of memory" in msg or "illegal" in msg):
                        raise
                    self.reason="capture_unsupported"
                    return fn(*models,*tensors)
            self.graph.replay()
            self.replays+=1
            # Downstream code is free to retain outputs across iterations.
            actual=tuple(v.clone() for v in self.outputs)
        if self.checks<5:
            expected=fn(*models,*tensors)
            if (len(actual)!=len(expected) or not all(
                    x.dtype==y.dtype and torch.equal(x,y)
                    for x,y in zip(actual,expected,strict=True))):
                self.reason="evidence_mismatch"
                return expected
            self.checks+=1
        return actual

    def report(self):
        return dict(checks=self.checks,replays=self.replays,disabled=self.reason)


class FullBatches:
    """A fixed number of independent branches for one recording.

    Branch outputs are cloned on the owning stream before returning and
    inputs are external allocations. Independent replays on that same
    stream can reuse scratch even when a branch is skipped. Never share
    the pool with another recording, an auxiliary stream or OCR worker.
    """
    def __init__(self, *, share_pool=False):
        self.branches={}
        self.pools={} if share_pool else None

    def run(self,stage,fn,models,*tensors):
        if stage not in self.branches:
            pool=None
            if self.pools is not None:
                stream=torch.cuda.current_stream()
                key=(stream.device,stream.cuda_stream)
                if key not in self.pools:
                    self.pools[key]=torch.cuda.graph_pool_handle()
                pool=self.pools[key]
            self.branches[stage]=Branch(models,tensors,pool=pool)
        return self.branches[stage].run(fn,models,tensors)

    def report(self):
        return {stage:branch.report() for stage,branch in self.branches.items()}

    def close(self):
        """After stream completion, discard graphs before their captured addresses."""
        for branch in self.branches.values():
            if branch.graph is not None:
                branch.graph.reset()
                branch.graph=None
        self.branches.clear()
        if self.pools is not None:
            self.pools.clear()
