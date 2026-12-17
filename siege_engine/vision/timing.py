"""Low-overhead wall and stream timings for a bounded extraction.

CUDA events describe intervals on the inference stream, including idle time
and dependencies. They are not kernel busy times or a second set of costs to
add to the wall times. No synchronization is inserted between operations.
"""
from collections import Counter
from time import perf_counter


class Timings:
    def __init__(self, stream):
        self.stream = stream
        self.host = Counter()
        self.count = Counter()
        self.events = []
        self._mark(None)

    def _mark(self, label):
        if self.stream is not None:
            import torch
            event = torch.cuda.Event(enable_timing=True)
            event.record(self.stream)
            self.events.append((label, event))
        now = perf_counter()
        if label:
            self.host[label] += now - self.at
            self.count[label] += 1
        self.at = now

    def end(self, label):
        self._mark(label)

    def summary(self):
        if self.events:
            self.events[-1][1].synchronize()
        spans = Counter()
        for (_, a), (key, b) in zip(self.events, self.events[1:]):
            spans[key] += a.elapsed_time(b) / 1000
        return {key: dict(host_s=round(s, 5), calls=self.count[key],
                          stream_span_s=round(spans[key], 5) if self.events else None)
                for key, s in self.host.items()}
