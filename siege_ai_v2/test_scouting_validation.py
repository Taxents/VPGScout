"""Synthetic reviewers for protocol tests only. No live review is produced."""
import copy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from . import scouting_validation as review
from .test_player_scouting import example_report


def fixture():
    doc=example_report()
    doc.update(start=230, vod="125", frames=[{}]*6100)
    doc["control"]["clock_anchors"]=[[120,3],[1400,1300],[2660,2750],
                                      [3100,2700],[4500,4110],[5980,5500]]
    doc["players"]=[dict(uid=i,username="player"+str(i),position="CM",
                         club=("Home" if i<=11 else "Away")) for i in range(1,23)]
    doc["players"][0]["username"]="</script><img src=x>"
    e=doc["control"]["edges"][0]
    e["candidates"]["actor"]["uid"]=2
    e["candidates"]["receiver"]["uid"]=14
    return doc


def response(key,name):
    return dict(batch=key["batch"],rubric=review.RUBRIC,reviewer=name,
                reviews={q["code"]:dict(complete=True,full_motion=True,events=[],hidden=[])
                         for q in key["items"]})


class Windows(unittest.TestCase):
    def setUp(self):
        self.doc=fixture()
        self.items=review.assemble(self.doc,"a"*64,review.DEFAULTS)
        self.key=dict(rubric=review.RUBRIC,policy=review.DEFAULTS,items=self.items,
                      split="development",skipped={})
        self.key["batch"]=review.digest(self.key)
        self.a=response(self.key,"Scout 1")
        self.b=response(self.key,"Scout 2")
        self.r=response(self.key,"Referee")

    def decide(self):
        self.r["sources"]=[review.digest(x) for x in (self.a,self.b)]
        return review.consensus(self.key,self.a,self.b,self.r)

    def test_stratified_same_windows_without_actions(self):
        self.assertEqual(len(self.items),10)
        changed=copy.deepcopy(self.doc)
        changed["control"]["edges"]=[]
        changed["control"]["spells"]=[]
        changed["frames"]=[dict(live=False,cut=True)]*6100
        self.assertEqual(review.assemble(changed,"a"*64,review.DEFAULTS),self.items)
        self.assertEqual([x["public"]["half"]for x in self.items],[1]*5+[2]*5)
        for q,p in zip(self.items,self.items[1:]):
            self.assertLessEqual(q["end"],p["start"])
            self.assertEqual(q["end"]-q["start"],108)
            self.assertEqual(q["public"]["offset"]*6,self.doc["start"]*6+q["start"])
        blind=review.encoded(review.public(self.key))
        for word in ("revision","report","predicted","tactics","moment","control","candidate","rating","ground_truth"):
            self.assertNotIn('"'+word+'"',blind)

    def test_missing_final_minutes_or_break_stay_out(self):
        times=self.doc["control"]["clock_anchors"]
        for subset in (times[:-1],times[:2]+times[4:],times[:-1]+[[5980,5252]],times[::-1]):
            self.assertIsNone(review.periods(subset,6100))
        del self.doc["control"]["clock_anchors"]
        self.assertEqual(review.assemble(self.doc,"a"*64,review.DEFAULTS),[])

    def test_reviewers_and_adjudicator_have_separate_roles(self):
        a,b,r=self.a,self.b,self.r
        b["reviewer"]=" SCOUT  １ "
        with self.assertRaises(ValueError):self.decide()
        b["reviewer"]="other"
        r["reviewer"]="other"
        with self.assertRaises(ValueError):self.decide()
        r["reviewer"]="third"
        self.decide()
        r["sources"].reverse()
        with self.assertRaises(ValueError):review.consensus(self.key,a,b,r)
        r["sources"]=[review.digest(x) for x in (a,b)]
        a["reviews"][self.items[0]["code"]]["events"].append(
            dict(team="home",tick=2,outcome="change",actor=3,receiver=14))
        with self.assertRaises(ValueError):review.consensus(self.key,a,b,r)

    def test_unobservable_union_and_missing_identity(self):
        code=self.items[0]["code"]
        self.a["reviews"][code]["hidden"]=[[0,6],[24,54]]
        self.b["reviews"][code]["hidden"]=[[18,40],[61,64]]
        self.r["reviews"][code]["events"]=[dict(team="home",tick=6,outcome="change",actor=None,receiver=14),
                                          dict(team="home",tick=22,outcome="transfer",actor=10,receiver=11)]
        labels,report=self.decide()
        self.assertEqual(sum(w["end"]-w["start"] for w in labels["windows"]),1080)
        self.assertEqual(sum(w["end"]-w["start"] for w in labels["windows"] if not w["observable"]),45)
        events=[e for w in labels["windows"] for e in w["changes"]]
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]["tick"],self.items[0]["start"]+6)
        self.assertIsNone(events[0]["actor"])
        self.assertIsNone(report["rates"]["actor_precision"]["value"])

    def test_hidden_and_wrong_side_events_or_incomplete_reviews_rejected(self):
        e=dict(team="home",outcome="transfer",tick=71,actor=10,receiver=11)
        code=self.items[0]["code"]
        for change in (dict(complete=False),dict(full_motion=False),
                       dict(hidden=[[50,60],[55,70]]),dict(hidden=[[-1,108]]),
                       dict(events=[e],hidden=[[50,108]]),dict(events=[e,e]),
                       dict(events=[dict(e,receiver=10)]),dict(events=[dict(e,actor=16)]),
                       dict(events=[dict(e,receiver=15)]),dict(events=[dict(e,tick=True)]),
                       dict(events=[dict(e,tick=108)]),dict(events=[dict(e,outcome="change")])):
            a=copy.deepcopy(self.a)
            a["reviews"][code].update(change)
            with self.assertRaises(ValueError):review.validate(self.key,a)
        bad=copy.deepcopy(self.key)
        bad["items"][0]["end"]+=1
        with self.assertRaises(ValueError):review.validate(bad,self.a)
        self.a["reviews"].pop(code)
        with self.assertRaises(ValueError):self.decide()

    def test_frozen_original_and_reviewer_page(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        folder=root/"45"
        revision=folder/"history"/("a"*64)
        revision.mkdir(parents=True)
        page=("const data="+json.dumps(self.doc)+";").encode()
        record=dict(fixture=45,key="a"*64,revision=self.doc["revision"],
                    files={"index.html":sha256(page).hexdigest()})
        (revision/"index.html").write_bytes(page)
        for base in (folder,revision):
            (base/"refresh.json").write_text(json.dumps(record))
        path,n,skipped=review.make(root,[45],root/"work")
        self.assertEqual((n,skipped),(10,{}))
        out=(path/"review.html").read_text(encoding="utf-8")
        self.assertNotIn("</script><img",out)
        self.assertNotIn("a"*64,out)
        key=json.loads((path/"key.json").read_bytes())
        a,b,r=(response(key,n)for n in ("one","two","three"))
        review.render(key,path/"adjudicate.html",[a,b])
        r["sources"]=[review.digest(x)for x in (a,b)]
        first=key["items"][0]["code"]
        r["reviews"][first]["events"]=[dict(tick=17,outcome="transfer",team="home")]
        result=review.adjudicate(root,key,a,b,r)
        self.assertFalse(result["publication"])
        self.assertEqual(result["combined"]["counts"]["missed"],1)
        (revision/"index.html").write_bytes(page+b" ")
        with self.assertRaises(ValueError):review.adjudicate(root,key,a,b,r)
        with self.assertRaises(ValueError):review.make(root,[45],root/"work")


if __name__=="__main__":
    unittest.main()
