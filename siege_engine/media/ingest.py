"""Streaming VOD ingestion: bounded MPEG-TS ring buffer, YouTube adapter & I-frame indexer.

Eliminates the full-VOD temp-download wait before NVDEC starts, adds local YouTube VOD
resolution via `yt-dlp` (zero cloud APIs), and indexes multi-match broadcasts once via
I-frame-only (`AVDISCARD_NONKEY`) scanning into `vod_match_segments`.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
import re
import shutil
import subprocess
import threading


_YT_RE = re.compile(
    r"^https?://(?:www\.|m\.)?(?:youtube\.com/watch\?v=|youtu\.be/)([A-Za-z0-9_-]{11})(?:[&?].*)?$"
)


class StreamingRingBuffer:
    """Bounded thread-safe byte ring buffer so NVDEC decodes while HLS segments download."""

    def __init__(self, max_bytes: int = 96 * 1024 * 1024, prefill_chunks: int = 2):
        self._max_bytes = int(max_bytes)
        self._prefill_chunks = int(prefill_chunks)
        self._chunks: deque[bytes] = deque()
        self._buffered = 0
        self._closed = False
        self._error: BaseException | None = None
        self._cond = threading.Condition()

    def write(self, data: bytes) -> None:
        if not data:
            return
        with self._cond:
            while self._buffered + len(data) > self._max_bytes and not self._closed:
                self._cond.wait(timeout=0.25)
            if self._closed:
                return
            self._chunks.append(data)
            self._buffered += len(data)
            self._cond.notify_all()

    def close(self, error: BaseException | None = None) -> None:
        with self._cond:
            self._closed = True
            if error is not None:
                self._error = error
            self._cond.notify_all()

    def read_chunk(self, timeout: float = 15.0) -> bytes | None:
        """Wait for initial prefill (2 segments), then stream chunks in order."""
        with self._cond:
            while (
                not self._closed
                and len(self._chunks) < self._prefill_chunks
                and self._buffered < self._max_bytes // 2
            ):
                if not self._cond.wait(timeout=timeout):
                    break
            while not self._chunks and not self._closed:
                if not self._cond.wait(timeout=timeout):
                    return None
            if self._error is not None:
                raise self._error
            if not self._chunks:
                return None
            self._prefill_chunks = 1
            chunk = self._chunks.popleft()
            self._buffered -= len(chunk)
            self._cond.notify_all()
            return chunk

    @property
    def buffered_bytes(self) -> int:
        with self._cond:
            return self._buffered


@dataclass(frozen=True)
class ResolvedStream:
    source_type: str  # 'youtube_vod' | 'twitch_vod' | 'local_file'
    source_key: str
    stream_url: str
    duration_sec: float
    title: str
    height: int


def is_youtube_url(url: str) -> bool:
    return bool(_YT_RE.match(str(url or "").strip()))


def resolve_youtube_vod(url: str, *, max_height: int = 720, timeout: float = 20.0) -> ResolvedStream:
    """Resolve a public YouTube VOD URL locally via installed `yt-dlp` (no API keys)."""
    m = _YT_RE.match(str(url or "").strip())
    if not m:
        raise ValueError("Not a valid YouTube VOD URL")
    vid = m.group(1)
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError("yt-dlp is not installed on PATH; install locally to enable YouTube VOD ingestion")
    fmt = f"best[height<={int(max_height)}][ext=mp4]/best[height<={int(max_height)}]/best"
    proc = subprocess.run(
        [exe, "--no-playlist", "--dump-single-json", "-f", fmt, url],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"yt-dlp failed for {vid}: {proc.stderr.strip()[:200]}")
    meta = json.loads(proc.stdout)
    stream_url = meta.get("url")
    if not stream_url:
        raise RuntimeError(f"No direct stream URL resolved for YouTube video {vid}")
    return ResolvedStream(
        source_type="youtube_vod",
        source_key=f"youtube:{vid}",
        stream_url=str(stream_url),
        duration_sec=float(meta.get("duration") or 0.0),
        title=str(meta.get("title") or ""),
        height=int(meta.get("height") or max_height),
    )


def scan_keyframes_av(path: str, *, max_frames: int = 6000):
    """Yield `(pts_sec, rgb_ndarray)` for video I-frames only using PyAV (`AVDISCARD_NONKEY`)."""
    import av

    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.codec_context.skip_frame = "NONKEY"
        stream.thread_type = "AUTO"
        tb = float(stream.time_base) if stream.time_base else (1.0 / 30.0)
        count = 0
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            yield float(frame.pts) * tb, frame.to_ndarray(format="rgb24")
            count += 1
            if count >= max_frames:
                break
