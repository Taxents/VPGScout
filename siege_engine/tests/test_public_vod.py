"""End-to-end download ordering, cancellation, receipt and cache controls."""
import asyncio
from contextlib import asynccontextmanager
import hashlib
from io import BytesIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from siege_engine.media import public_vod as media
from siege_engine.vision.decoder import Source


def catalog(n=14):
    return [media.Piece(i*1_000_000,(i+1)*1_000_000,
                        f"https://media.ttvnw.net/{i}.ts?token=redacted") for i in range(n)]


class DownloadTests(unittest.TestCase):
    def test_playback_unavailable_and_transport_are_distinct_and_sanitized(self):
        from siege_engine.pipeline import safe_message
        secret="signed.invalid/private?token=redacted"
        for error,category in ((RuntimeError(secret),"playback_unavailable"),
                               (OSError(secret),"playback_request")):
            with patch.object(media,"resolve_twitch_hls_url",side_effect=error) as resolve:
                with self.assertRaises(media.TransferError) as fault:
                    media.resolve("12345")
                resolve.assert_called_once()
            self.assertEqual(fault.exception.measurements,{"transfer_error":category})
            self.assertFalse(fault.exception.transient)
            self.assertNotIn(secret,str(fault.exception))
            self.assertEqual("playback unavailable" in safe_message(fault.exception),
                             category=="playback_unavailable")
        for error,expected in ((media.SubOnlyVodError(secret),PermissionError),
                               (InterruptedError(),InterruptedError)):
            with patch.object(media,"resolve_twitch_hls_url",side_effect=error):
                with self.assertRaises(expected):
                    media.resolve("12345")
        with patch.object(media,"resolve_twitch_hls_url",return_value=(secret,720)), \
                patch.object(media,"_read",side_effect=OSError(secret)):
            with self.assertRaises(media.TransferError) as fault:
                media.resolve("12345")
        self.assertEqual(fault.exception.measurements,{"transfer_error":"media_playlist"})

    def test_only_interrupted_part_is_retried_and_never_partially_committed(self):
        import httpx
        parts=catalog(5)
        urls=[p.url for p in parts]
        seen=[]
        cache=media.Pieces()
        @asynccontextmanager
        async def stream(method,url):
            i=urls.index(url)
            seen.append(i)
            retry=i==2 and seen.count(i)==1
            async def blocks(chunk_size):
                yield b"G"
                if retry:
                    raise httpx.ReadTimeout("truncated at "+url)
                yield bytes([i])
            yield SimpleNamespace(status_code=200,aiter_raw=blocks)
        sink=BytesIO()
        digest=hashlib.sha256()
        result=asyncio.run(media._range(SimpleNamespace(stream=stream),parts,sink,
                               digest,lambda:None,lambda *args:None,3,cache,False))
        expected=b"".join(b"G"+bytes([i]) for i in range(5))
        self.assertEqual((sink.getvalue(),result,digest.digest()),(expected,10,hashlib.sha256(expected).digest()))
        self.assertCountEqual(seen,[0,1,2,2,3,4])
        self.assertEqual((cache.retries,cache.transferred),(1,10))

    def test_access_denials_retry_after_and_repeated_interruptions_are_bounded(self):
        for status,headers,expected in [(401,{},1),(403,{},1),(404,{},1),(429,{},1),
                                        (302,{},1),(503,{"retry-after":"30"},1),(502,{},3)]:
            with self.subTest(status=status):
                calls=[]
                @asynccontextmanager
                async def stream(method,url):
                    calls.append(url)
                    yield SimpleNamespace(status_code=status,headers=headers)
                sink=BytesIO()
                with self.assertRaises(media.TransferError) as fault:
                    asyncio.run(media._range(SimpleNamespace(stream=stream),catalog(1),sink,
                                hashlib.sha256(),lambda:None,lambda *args:None,1,None,False))
                self.assertEqual(len(calls),expected)
                self.assertEqual(sink.getvalue(),b"")
                self.assertNotIn("redacted",str(fault.exception.measurements))
                self.assertEqual(fault.exception.measurements["segment_retries"],expected-1)

    def test_pause_between_transport_attempts_wins_immediately(self):
        calls=[]
        async def fail(client,p):
            calls.append(p)
            raise media.TransferError("interrupted_segment",transient=True)
        def guard():
            if calls:
                raise InterruptedError()
        with patch.object(media,"_segment",fail),self.assertRaises(InterruptedError):
            asyncio.run(media._range(object(),catalog(1),BytesIO(),hashlib.sha256(),
                                     guard,lambda *args:None,1,None,False))
        self.assertEqual(len(calls),1)

    def test_sliding_window_is_ordered_bounded_reuses_measurements_and_cleans_up(self):
        parts=catalog()
        data={p:b"G"+bytes([i])*99 for i,p in enumerate(parts)}
        cache=media.Pieces(650)
        cache.record(parts[1],data[parts[1]],downloaded=True,retain=True)
        started=[]
        progress=[]
        maximum=0
        async def hit(client,p):
            nonlocal maximum
            started.append(p)
            maximum=max(maximum,parts.index(p)-len(progress)+1)
            if p==parts[0]:
                for _ in range(3):
                    await asyncio.sleep(0)
                self.assertEqual(len(started),7)
            return data[p]
        def inspect(path):
            return Source(Path(path),0,1280,720,1,90000,11,11+14*90000,30,1,"h264")
        with (tempfile.TemporaryDirectory() as temp,patch.object(media,"inspect",inspect),
              patch.object(media,"_segment",hit)):
            with media.recording("12345",.15,13.8,base=temp,catalog=parts,pieces=cache,parallel=32,
                                 progress=lambda count,total:progress.append((count,total))) as result:
                expected=b"".join(data.values())
                self.assertEqual(result.src.path.read_bytes(),expected)
                self.assertEqual(result.sha,hashlib.sha256(expected).hexdigest())
                self.assertEqual((result.start,result.end),(13511,1255511))
                self.assertEqual((cache.hits,cache.size,cache.transferred),(1,0,len(expected)))
                self.assertEqual(progress,[(k+1,14) for k in range(14)])
                self.assertEqual(maximum,8)
                self.assertEqual((len(started),len(set(started))),(13,13))
            self.assertEqual(list(Path(temp).iterdir()),[])

    def test_guard_interrupts_inflight_work_and_cleans_every_task(self):
        started=[]
        closed=[]
        async def blocked(client,p):
            started.append(p)
            try:
                await asyncio.Event().wait()
            finally:
                closed.append(p)
        def pause():
            if started:
                raise InterruptedError()
        with tempfile.TemporaryDirectory() as temp,patch.object(media,"_segment",blocked):
            with self.assertRaises(InterruptedError):
                with media.recording("12345",0,10,base=temp,catalog=catalog(),pulse=pause):
                    self.fail("An incomplete source was exposed")
            self.assertEqual(set(started),set(closed))
            self.assertEqual(len(closed),8)
            self.assertEqual(list(Path(temp).iterdir()),[])

    def test_restricted_redirect_or_transport_failure_cannot_log_signed_url(self):
        import httpx
        part=catalog(1)[0]
        for code in (301,403,503,0):
            @asynccontextmanager
            async def stream(method,url):
                if not code:
                    raise httpx.ReadTimeout("failure at "+url)
                yield SimpleNamespace(status_code=code)
            with self.subTest(code=code),self.assertRaises(OSError) as exc:
                asyncio.run(media._segment(SimpleNamespace(stream=stream),part))
            self.assertNotIn("redacted",str(exc.exception))

    def test_stdlib_fallback_retains_transport_order(self):
        sink=BytesIO()
        source=catalog(4)
        with patch.object(media,"_piece",side_effect=lambda p:bytes([source.index(p)])):
            n=asyncio.run(media._range(None,source,sink,hashlib.sha256(),lambda:None,
                                      lambda *args:None,3,None,False))
        self.assertEqual((n,sink.getvalue()),(4,bytes(range(4))))
