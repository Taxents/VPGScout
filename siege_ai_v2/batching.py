"""One CPU reader ahead of CUDA. The indexed spill file is single-reader only."""
from concurrent.futures import ThreadPoolExecutor
import torch


def camera_batches(frames, live, size, prefetch, first=0, stop=None):
    if stop is None:stop=len(frames)
    if size < 1 or len(live)!=len(frames) or not 0<=first<=stop<=len(frames):
        raise ValueError('Invalid batch size or mask length')

    def decode(start):
        indices = range(start,min(start+size,stop))
        return indices,[frames[i] for i in indices if live[i]]

    starts = iter(range(first,stop,size))
    if not prefetch or first==stop:
        for start in starts:
            yield decode(start)
        return
    with ThreadPoolExecutor(max_workers=1,thread_name_prefix='video-reader') as pool:
        pending = pool.submit(decode,next(starts))
        for start in starts:
            current = pending.result()
            pending = pool.submit(decode,start)
            yield current
        yield pending.result()


class CameraInference:
    """Preserve frame order and precision. Retry one split on CUDA allocation failure."""
    def __init__(self,detector,size):
        self.detector = detector
        self.limit = size
        self.retries = 0

    def detect(self,batch):
        def run():
            result = []
            for start in range(0,len(batch),self.limit):
                result.extend(self.detector.detect_batch(batch[start:start+self.limit]))
            if len(result)!=len(batch):
                raise ValueError('Detector lost frames')
            return result
        try:
            return run()
        except torch.cuda.OutOfMemoryError:
            if self.detector.device!='cuda' or min(self.limit,len(batch))<2:
                raise
            self.limit = min(self.limit,len(batch))//2
            self.retries += 1
        # Release the exception traceback and its tensors before trying again.
        torch.cuda.empty_cache()
        return run()
