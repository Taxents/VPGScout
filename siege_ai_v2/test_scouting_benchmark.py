import unittest
from .scouting_benchmark import score,summarize,evaluate
from .scouting_opportunities import rows,context
from .scouting_blind import prepare
from collections import Counter


class BenchmarkTests(unittest.TestCase):
    def test_motion_crossing_and_tied_exit(self):
        from .scouting_crossings import alternatives
        points=[[(abs(i),0),(-abs(i),0)] for i in range(-4,5)]
        same,swap=alternatives(points)
        self.assertEqual(swap[0],0)
        self.assertGreater(same[0],swap[0])
        points=[[(1,0),(-1,0)]]*3+[[(0,0),(0,0)]]*3+[[(0,1),(0,-1)]]*3
        same,swap=alternatives(points)
        self.assertEqual(same[0],swap[0])

    def test_blind_attribution_follows_corrections(self):
        from .scouting_review import open_review,register,decide,undo
        from .scouting_consensus import observe,components
        from .test_scouting_engine import fixture
        c=open_review(":memory:")
        self.addCleanup(c.close)
        register(c,"abc",5,fixture()*4,{0:[1,2],1:[3]})
        key=dict(batch="test",rubric=2,items={"x":dict(revision="abc",fixture=5,start=12,
                                                       slot=1,kind="wide movement")})
        records=[dict(batch="test",rubric=2,reviewer=name,votes={"x":dict(before="yes",after="effective")})
                 for name in ("a","b")]
        def cases():
            return observe(key,records,[c])["cases"]
        self.assertFalse(cases())
        first=decide(c,"abc",1,0,25,1,"c","test")
        self.assertEqual(cases()[0]["uid"],1)
        self.assertIsNone(components(cases())[0]["match_balanced_fraction"])
        change=decide(c,"abc",1,0,25,2,"c","test",first)
        self.assertEqual(cases()[0]["uid"],2)
        undo(c,change,"c","restore")
        self.assertEqual(cases()[0]["uid"],1)
        records[1]["reviewer"]="C"
        self.assertFalse(cases())
        with self.assertRaises(ValueError):
            observe(key,records,[c,c])

    def test_duplicates_unknown_and_wrong(self):
        p=[dict(tick=9,team="away",actor=2),dict(tick=10,team="away",actor=3),
           dict(tick=31,team="away")]
        t=[dict(tick=10,team="home",actor=2),dict(tick=30,team="away",actor=3),dict(tick=99)]
        result=score(p,t,2)
        for k in ("duplicates","false_positive","actor_wrong","actor_abstained","team_correct","team_wrong","missed"):
            self.assertEqual(result[k],1,k)
        self.assertIsNone(summarize({1:result})["rates"]["team_recall"]["exploratory_fixture_p05"])

    def test_maximum_matching(self):
        pred=[dict(tick=t) for t in (3,6)]
        truth=[dict(tick=t) for t in (0,4)]
        self.assertEqual(score(pred,truth,3)["matched"],2)
        self.assertEqual(evaluate(dict(tolerance_ticks=2,windows=[]),None)["status"],"withheld")

    def test_defence_order_and_ambiguity(self):
        def p(j,x,y):
            return [j,14+x*194/105,11+y*106/68,1]
        f=dict(live=True,ball=[55,64,1],team=[p(0,4,34),p(1,21,34),p(2,15,37)]+
               [p(i,38,5*i) for i in range(3,11)],other=[p(0,22,34),p(1,100,34)]+
               [p(i,65,5*i) for i in range(2,11)])
        data=dict(id=1,revision="test",frames=[f]*25,aftermath=[],
                  actions=dict(spells=[dict(start=12,slot=11)],movement=[]))
        cases=list(rows(data,Counter()))
        self.assertEqual([r["kind"] for r in cases],["goal protection","defensive cover"])
        for r in cases:
            item,key=prepare(data,r)
            self.assertEqual(item["samples"][12][11][:2],[22,34])
            self.assertEqual(key["slot"],r["slot"])
        windows=context(data)["cases"]
        self.assertEqual(len(windows),2)
        first=windows[0]["samples"][0]
        self.assertEqual((first["depth"],first["rank"],first["line"]),(4,1,15))
        f["team"][5][3]=2
        self.assertIsNone(context(data)["cases"][0]["samples"][0]["rank"])
        f["team"][0][3]=7
        self.assertEqual(list(rows(data,Counter())),[])
