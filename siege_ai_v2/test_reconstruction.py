import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from .reconstruct import assignment,clean,track,reconstruct,register,presence
from .review_summary import project
from .revision import publish,activate,gaps


class Reconstruction(unittest.TestCase):
    def test_presence_needs_both_sides(self):
        rows=[[(t,15,230)] for t in range(6)]
        self.assertEqual([t for t,_ in presence(rows,[True]*6,{3})],[1,4])

    def test_review_projection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            sub=root/"fixture"
            sub.mkdir()
            data=dict(schema=2,id=55,frames=[dict(team=[],other=[],ball=None,control="unknown",
                cut=False,live=True)],fps=6,analysis_eligible=False,roles={},vod="1",start=1,
                episodes=[dict(rows=[["Collection",0,"unknown"],["Loss",0,"unknown"]])])
            publish(sub,data)
            rev=activate(root,sub)
            db=sqlite3.connect(sub/"review.sqlite")
            db.execute("CREATE TABLE reviews(revision,episode,item,state,note)")
            db.executemany("INSERT INTO reviews VALUES(?,0,0,'confirmed','test')",[(rev,),("stale",)])
            db.commit()
            a=project(root)
            self.assertEqual(a,project(root))
            self.assertEqual(a[55]["reviewed"],{"confirmed":1,"open":1})
            db.execute("UPDATE reviews SET state='open',note=''")
            db.commit()
            self.assertEqual(project(root)[55]["reviewed"],{"open":2})
            self.assertEqual(project(root)[55]["player_credits"],[])
            db.close()
    def test_capacity(self):
        self.assertEqual(len(assignment([(1,2),(2,2)],[(1,2)],1.6)),1)
        self.assertEqual(clean([[(2,3,200)],[(2,3,210)]]),[[],[]])

    def test_cuts(self):
        pts=[[(i,10,240)] for i in range(10)]
        paths=track(pts,[True]*10,{5})
        self.assertEqual([[t for t,_ in path] for path in paths],[list(range(5)),list(range(5,10))])

    def test_crossing(self):
        rows=[[(x,10,255),(10-x,10,255)] for x in range(11)]
        self.assertTrue(all(not (path[0][0]<5<path[-1][0]) for path in track(rows,[True]*11,set())))

    def test_peer(self):
        p=[[[[t+30,30,240]],[]] for t in range(12)]
        peer=dict(enumerate(p))
        blind=p[:4]+[[[],[]] for _ in range(4)]+p[8:]
        for valid,cuts,n in [(set(),set(),0),(set(range(12)),{5},0),(set(range(12)),set(),4)]:
            f,links=reconstruct(blind,peer,[True]*12,cuts,valid)
            self.assertEqual(len(links),n)
            self.assertTrue(all(f[t][side][0][4]=="peer" for t,side,*_ in links))

    def test_mistimed(self):
        p=[[[[30+i,30,240] for i in range(6)],[[80+i,40,240] for i in range(6)]] for _ in range(300)]
        valid,_=register(p,dict(enumerate(p)),[True]*300,set(),[(0,300)])
        self.assertFalse(valid)

    def test_boundary(self):
        frames=[dict(live=True,team=[],cut=i==2) for i in range(4)]
        self.assertEqual(len(gaps(dict(frames=frames,roles={"4":"RB"},fps=6),[])),2)

    def test_restart_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            data=dict(schema=2,id=5,frames=[dict(team=[],other=[])],fps=6,analysis_eligible=False)
            a,b=root/"a",root/"b"
            a.mkdir();b.mkdir()
            publish(a,data)
            first=activate(root,a)
            self.assertEqual(first,activate(root,a))
            publish(b,dict(data,extra=1))
            newer=activate(root,b)
            self.assertNotEqual(first,newer)
            self.assertEqual(first,activate(root,a))
            (b/"timeline.json").write_text("{}")
            with self.assertRaises(ValueError):
                activate(root,b)
            db=sqlite3.connect(root/"review-library.sqlite")
            self.assertEqual(db.execute("SELECT rev FROM active").fetchall(),[(first,)])
            self.assertEqual(db.execute("SELECT count(*) FROM revisions").fetchone()[0],2)
            db.close()
