"""Private work queues, independent feeds and one-use measurement caches."""
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import Mock, patch

from siege_ai_v2 import scouting_dispatch as dispatch, scouting_sources as sources
from siege_engine.media.locator import located, Locator
from siege_engine.media.public_vod import Pieces, Piece
from siege_engine import jobs, pipeline


class Routing(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.root=Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.db=self.root/"private.sqlite"
        self.progress=Mock()
        self.feed=[{"vod":"42161234"},{"vod":"42161235"}]
        for module,name,result in (
                (dispatch,"excluded",False),(dispatch,"verified_folder",None),
                (dispatch,"signature","test"),(sources,"fixture_tags",("AAA","BBB")),
                (dispatch,"due",True)):
            stack.enter_context(patch.object(module,name,return_value=result))
        self.record=stack.enter_context(patch.object(dispatch,"record"))

    def views(self,processor,retry):
        return dispatch.process_views(self.db,object(),222,self.progress,
                                      views=self.feed,processor=processor,second_pass=retry)

    def test_fresh_camera_precedes_fallback_without_discarding_it(self):
        one,two=self.feed
        ok={"status":"complete","revision":"verified"}
        spec=(one["vod"],600,1020,["AAA","BBB"])
        later=dispatch.SecondPass(spec)
        retry=Mock()
        processor=Mock(side_effect=[later,ok])
        self.assertEqual(self.views(processor,retry),ok)
        self.assertEqual(processor.call_count,2)
        retry.assert_not_called()
        self.assertEqual(self.record.call_args.args[2],two["vod"])
        self.record.reset_mock()
        retry.return_value=ok
        processor=Mock(side_effect=[later,sources.NotPublic()])
        self.assertEqual(self.views(processor,retry),ok)
        self.assertEqual(retry.call_args.args[4],spec)
        self.assertEqual([r.args[4] for r in self.record.call_args_list],["restricted","accepted"])

    def test_interruption_abandons_deferred_work_and_never_reports_success(self):
        retry=Mock()
        processor=Mock(side_effect=[dispatch.SecondPass(("42161234",0,900,[])),InterruptedError()])
        with self.assertRaises(InterruptedError):
            self.views(processor,retry)
        retry.assert_not_called()
        self.record.assert_not_called()

    def test_range_cache_reuses_bytes_once_and_never_overflows(self):
        pool=Pieces(9)
        a,b=Piece(0,100,"one"),Piece(100,200,"two")
        with patch("siege_engine.media.public_vod._piece",return_value=b"123456") as grab:
            pool.read(a)
            pool.read(b)
            pool.read(b,retain=False)
            self.assertEqual((pool.size,pool.transferred,pool.hits,grab.call_count),(0,12,1,2))
            pool.read(a)
            pool.clear()
            self.assertEqual(pool.size,0)
            self.assertFalse(pool.items)

    def test_candidate_caches_follow_unique_view_and_are_released_on_abort(self):
        probes=[]
        def inspect(probe,item,tags,window):
            probes.append(probe)
            probe.pieces.read(Piece(0,100,"public"))
            if item is self.feed[0]:
                raise sources.TagsRequired()
            return (probe.vod,120,1050,["AAA","BBB"])
        def resolve(db,mid,tags,*,vod,window,inspector):
            with self.assertRaises(sources.TagsRequired):
                inspector(self.feed[0],tags,window)
            return inspector(self.feed[1],tags,window)
        with (patch.object(Locator,"inspect",inspect),patch.object(sources,"resolve",resolve),
              patch("siege_engine.media.public_vod._piece",return_value=b"abc")):
            with self.assertRaises(InterruptedError):
                with located(self.db,222,self.progress) as (spec,chosen):
                    self.assertIs(chosen,probes[1])
                    self.assertEqual([p.pieces.size for p in probes],[0,3])
                    self.assertEqual(spec[0],chosen.vod)
                    raise InterruptedError()
        self.assertEqual([p.pieces.size for p in probes],[0,0])

    def test_reuse_needs_exact_selected_job(self):
        worker=pipeline.Pipeline(self.db,Mock())
        with self.assertRaisesRegex(ValueError,"one job"):
            worker.drain(None,"one",limit=1,locator=object())
        with self.assertRaisesRegex(ValueError,"one job"):
            worker.drain(None,"one",limit=2,selected=34,locator=object())
        spec=dict(mid=123,source_type="twitch_vod",vod="98653225",tags=["AAA","BBB"],
                  start=0,duration=990)
        with self.assertRaisesRegex(ValueError,"another request"):
            pipeline.prepare(self.db,spec,self.progress,locator=SimpleNamespace(vod="98653226"))
