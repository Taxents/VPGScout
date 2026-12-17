import json
from pathlib import Path
import tempfile
import unittest
import sqlite3

from .scouting_dossiers import forecast,freeze,restore,audit,instant
from .scouting_refresh import archive,digest


class DossierTests(unittest.TestCase):
    def test_worker_recovery_and_retry_history(self):
        from .scouting_pipeline import recover,attempt
        c=sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        c.execute("CREATE TABLE stages(status,reason)")
        c.execute("INSERT INTO stages VALUES('running',NULL)")
        recover(c)
        c.execute("INSERT INTO attempts(status) VALUES('running')")
        recover(c)
        self.assertEqual(c.execute("SELECT status FROM stages").fetchone()[0],"interrupted")
        for error in (InterruptedError,OSError):
            with self.assertRaises(error),attempt(c,Path.cwd(),"rev","names"):
                raise error()
        with attempt(c,Path.cwd(),"rev","names"):
            pass
        self.assertEqual([r[0] for r in c.execute("SELECT status FROM attempts ORDER BY id")],
                         ["interrupted","paused","failed","complete"])

    def test_forecast(self):
        self.assertIsNone(forecast([(1,"A"),(2,"A")]))
        self.assertIsNone(forecast(list(enumerate(["A","B"]*5))))
        r=forecast(list(enumerate(["","A","B","A","A","B","A","A","B","B"])))
        self.assertEqual((r["hits"],r["n"],r["ids"]),(5,8,list(range(1,9))))

    def test_available_only_at_capture(self):
        a,b=[instant(t) for t in ("2026-10-10T12:00Z","2026-10-12T12:00Z")]
        c=sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        game=dict(id=7,date="2026-10-11",clubs=["x","y"],names=["X","Y"])
        before=dict(upcoming=[dict(game,predictions=[dict(shape="A"),None])])
        after=dict(fixtures={7:dict(game,forms=["B","A"])})
        freeze(c,before,a)
        freeze(c,before,a)
        freeze(c,after,b)
        with self.assertRaises(ValueError):
            restore(c,"2026-10-10T12:00+01:00")
        old=restore(c,"2026-10-10T13:00+01:00")
        new=restore(c,b)
        self.assertNotIn("fixtures",old)
        self.assertEqual([x["correct"] for x in audit(old,new)],[False])
        new["fixtures"]["7"]["date"]="2026-10-13"
        self.assertFalse(list(audit(old,new)))
        c.execute("UPDATE snapshots SET checksum='damaged'")
        with self.assertRaises(ValueError):
            restore(c,b)

    def test_archive_survives_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            page=root/"index.html"
            snapshots=[]
            for text in ("first","second"):
                page.write_text(text)
                key=digest(page)
                (root/"refresh.json").write_text(json.dumps(dict(key=key,files={"index.html":key})))
                snapshots.append(archive(root,root))
            self.assertEqual([(p/"index.html").read_text() for p in snapshots],["first","second"])
            (snapshots[-1]/"index.html").write_text("damaged")
            with self.assertRaises(ValueError):
                archive(root,root)
