"""Read bounded ranges of normal public Twitch VODs. Never store playback tokens.

Each temporary source is owned by a context manager. Original MPEG-TS packet
timestamps are preserved. No transcoding or concat seeking. Private and
subscriber-only responses are terminal, and the next public source can be tried.
"""
from __future__ import annotations

import asyncio
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
import hashlib
from pathlib import Path
import re
import tempfile
from threading import Lock
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

from siege_ai_v2.hls_streamer import resolve_twitch_hls_url, SubOnlyVodError, TWITCH_GQL_HEADERS
from siege_engine.vision.decoder import inspect


class TransferError(OSError):
    """Only non-sensitive stage and transport categories cross the job boundary."""
    def __init__(self,category,*,transient=False):
        super().__init__("Public media request failed")
        self.transient=transient
        self.measurements={"transfer_error":category}


@dataclass(frozen=True)
class Piece:
    at_us: int
    end_us: int
    url: str


@dataclass(frozen=True)
class Recording:
    src: object
    start: int
    end: int
    offset_us: int
    sha: str
    vod: str
    bytes: int

    def video_us(self, pts):
        return self.offset_us + self.src.microseconds(pts - self.src.first)


def playlist(url, body):
    origin = urlsplit(url)
    if origin.scheme != "https" or not origin.hostname or not origin.hostname.endswith((
            ".ttvnw.net", ".cloudfront.net", ".twitch.tv", ".twitchcdn.net")):
        raise ValueError("Unsupported public media host")
    at, span, out = 0, None, []
    if not body.startswith("#EXTM3U") or "#EXT-X-ENDLIST" not in body:
        raise ValueError("Only completed VOD playlists are supported")
    for line in body.splitlines():
        line = line.strip()
        if line.startswith(("#EXT-X-KEY:", "#EXT-X-BYTERANGE:", "#EXT-X-MAP:",
                            "#EXT-X-DISCONTINUITY", "#EXT-X-GAP")):
            raise ValueError("Encrypted or discontinuous VOD range")
        if line.startswith("#EXTINF:"):
            span = int(Decimal(line.split(":",1)[1].split(",",1)[0]) * 1_000_000)
        elif line and not line.startswith("#"):
            part = urljoin(url, line)
            address = urlsplit(part)
            if (address.scheme != "https" or address.netloc != origin.netloc or
                    not address.path.endswith(".ts") or not span or not 0 < span <= 60_000_000):
                raise ValueError("Unexpected media segment")
            out.append(Piece(at, at + span, part))
            at += span
            span = None
    if not out:
        raise ValueError("No accessible media")
    return out


def _read(url, limit):
    headers = {"User-Agent": TWITCH_GQL_HEADERS["User-Agent"]}
    try:
        with urlopen(Request(url, headers=headers), timeout=18) as r:
            if urlsplit(r.geturl()).netloc != urlsplit(url).netloc:
                raise OSError("Unverified media redirect")
            data = r.read(limit + 1)
    except OSError as exc:
        # Redact signed URLs from tracebacks and status messages.
        raise OSError(f"Public media request failed ({getattr(exc, 'code', 'transport')})") from None
    if not data or len(data) > limit:
        raise OSError("Empty or oversized segment")
    return data


def _piece(piece):
    data = _read(piece.url, 64 << 20)
    if b"\x47" not in data[:200]:
        raise OSError("Invalid transport stream")
    return data


class Pieces:
    """Short-lived bounded reuse across discovery, camera probe and extraction.

    One instance belongs to one open recording. Never write URLs or media
    tokens to the catalogue, a report, the worker log or a persistent cache.
    """
    def __init__(self, budget=96 << 20):
        self.lock=Lock()
        self.items=OrderedDict()
        self.budget=budget
        self.size=self.hits=self.transferred=self.retries=0

    def retry(self):
        with self.lock:
            self.retries+=1

    def take(self,part):
        with self.lock:
            data=self.items.pop(part,None)
            if data is not None:
                self.hits+=1
                self.size-=len(data)
        return data

    def record(self,part,data,*,downloaded,retain):
        if downloaded:
            with self.lock:
                self.transferred+=len(data)
        if retain and len(data)<=self.budget:
            with self.lock:
                self.size-=len(self.items.pop(part,b""))
                while self.size+len(data)>self.budget:
                    self.size-=len(self.items.popitem(last=False)[1])
                self.items[part]=data
                self.size+=len(data)
        return data

    def read(self,part,*,retain=True):
        data=self.take(part)
        return self.record(part,_piece(part) if data is None else data,
                           downloaded=data is None,retain=retain)

    def clear(self):
        with self.lock:
            self.items.clear()
            self.size=0


def resolve(vod):
    if not re.fullmatch(r"[1-9][0-9]{3,15}", str(vod)):
        raise ValueError("Invalid public VOD identifier")
    try:
        url, height = resolve_twitch_hls_url(str(vod), prefer_height=720)
    except SubOnlyVodError:
        raise PermissionError("Restricted VOD") from None
    except InterruptedError:
        raise
    except RuntimeError:
        # A missing public playback grant or rendition is terminal for this
        # source. Never replay requests or copy signed URLs into job reports.
        raise TransferError("playback_unavailable") from None
    except (OSError,ValueError):
        raise TransferError("playback_request") from None
    try:
        body=_read(url,4 << 20).decode("utf-8")
    except InterruptedError:
        raise
    except (OSError,UnicodeError):
        raise TransferError("media_playlist") from None
    return playlist(url,body),height


async def _segment(client,part):
    """Bound every response while streaming. Never follow a signed redirect."""
    import httpx
    try:
        async with client.stream("GET",part.url) as reply:
            status=reply.status_code
            if status!=200:
                # Access, expiry, redirection and rate limits are terminal.
                # Never attempt another host, token or rendition.
                raise TransferError(f"http_{int(status)}",
                        transient=status in (408,500,502,503,504)
                        and "retry-after" not in getattr(reply,"headers",{}))
            data=bytearray()
            async for block in reply.aiter_raw(chunk_size=128<<10):
                if len(data)+len(block)>64<<20:
                    raise OSError("Oversized transport segment")
                data.extend(block)
    except (httpx.TimeoutException,httpx.NetworkError,httpx.RemoteProtocolError):
        raise TransferError("interrupted_segment",transient=True) from None
    except (httpx.HTTPError,httpx.InvalidURL):
        raise TransferError("transport") from None
    if b"\x47" not in data[:200]:
        raise OSError("Invalid transport stream")
    return bytes(data)


async def _range(client,parts,stream,digest,pulse,progress,window,pieces,retain):
    """Bound look-ahead even when the first response is the slowest."""
    # A single transient segment failure used to discard an entire match.
    # Keep one unfinished segment in its existing slot while retrying it.
    # The per-range cap bounds work if the host becomes unavailable.
    retries=0
    async def get(part):
        nonlocal retries
        cached=pieces.take(part) if pieces is not None else None
        if cached is not None:
            data=cached
        elif client is not None:
            for attempt in range(3):
                try:
                    data=await _segment(client,part)
                    break
                except TransferError as exc:
                    if not exc.transient or attempt==2 or retries>=6:
                        exc.measurements["segment_retries"]=retries
                        raise
                    pulse()
                    retries+=1
                    if pieces is not None:
                        pieces.retry()
        else:
            data=await asyncio.to_thread(_piece,part)
        if pieces is not None:
            pieces.record(part,data,downloaded=cached is None,retain=retain)
        return data

    pending={}
    cursor=size=0
    try:
        for i in range(len(parts)):
            pulse()
            while cursor<min(i+window,len(parts)):
                pending[cursor]=asyncio.create_task(get(parts[cursor]))
                cursor+=1
            while not pending[i].done():
                await asyncio.wait((pending[i],),timeout=.25)
                pulse()
            data=pending.pop(i).result()
            digest.update(data)
            size+=stream.write(data)
            del data
            progress(i+1,len(parts))
    finally:
        for task in pending.values():
            task.cancel()
        if pending:
            await asyncio.gather(*pending.values(),return_exceptions=True)
    return size


async def _download(parts,stream,digest,pulse,progress,parallel,pieces,retain):
    window=min(len(parts),max(1,min(8,parallel)))
    args=(parts,stream,digest,pulse,progress,window,pieces,retain)
    try:
        import httpx
    except ImportError:
        return await _range(None,*args)
    limits=httpx.Limits(max_connections=window,max_keepalive_connections=window)
    headers={"User-Agent":TWITCH_GQL_HEADERS["User-Agent"],"Accept-Encoding":"identity"}
    async with httpx.AsyncClient(limits=limits,headers=headers,timeout=18.,
                                 follow_redirects=False) as client:
        return await _range(client,*args)


@contextmanager
def recording(vod, start, duration, *, base=None, catalog=None, pulse=lambda: None,
              parallel=8, progress=lambda count,total: None, pieces=None, retain=False):
    pulse()
    if not 0 < duration <= 4 * 3600 or start < 0:
        raise ValueError("Invalid recording duration")
    lower = round(start * 1_000_000)
    upper = lower + round(duration * 1_000_000)
    if catalog is None:
        catalog, _ = resolve(vod)
    parts = [p for p in catalog if p.at_us < upper and p.end_us > lower]
    if not parts or parts[0].at_us > lower or parts[-1].end_us < upper - 1000:
        raise ValueError("Requested range extends beyond the recording")
    if base is not None:
        Path(base).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="studio-vod-", dir=base) as temp:
        path = Path(temp) / "range.ts"
        digest = hashlib.sha256()
        with path.open("xb") as f:
            size=asyncio.run(_download(parts,f,digest,pulse,progress,parallel,pieces,retain))
        src = inspect(path)
        start_pts = src.timestamp(Decimal(lower - parts[0].at_us) / 1_000_000)
        end_pts = src.timestamp(Decimal(upper - parts[0].at_us) / 1_000_000)
        if start_pts >= src.end or end_pts > src.end + src.time_den // max(src.time_num,1):
            raise OSError("Truncated public VOD range")
        yield Recording(src, start_pts, min(end_pts, src.end), parts[0].at_us,
                        digest.hexdigest(), str(vod), size)
