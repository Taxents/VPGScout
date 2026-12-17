"""Self-contained audit, identity lifetime and event-value isolation."""
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from siege_engine.export import standalone
from siege_engine.store import canonical, install
from siege_engine.tracking.timeline import AIR, LIVE, RADAR, REFERENCE, Timeline


class OfflineAudit(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.c = c = sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        install(c)
        self.rev = rev = "a"*64
        self.ctx = dict(mid=76,sha="roster",date="2026-01-03",teams=["A","B"],score=[1,0],
                        roster=[(203,"A<script>&"),(77,"Violet"),(56,"Withheld")])
        t = Timeline.empty(76, 900+np.arange(12)*10, [1,60], origin_pts=0)
        t.flags[:] = LIVE
        t.source[:] = RADAR
        t.xy[:] = [52.,34.]
        t.source[8:10,8] = REFERENCE
        t.disputes[3] = 1 | (1<<22)
        t.flags[3:5] |= AIR
        t.z[3:5] = 1.7
        t.flags[-1] = 0
        t.source[-1] = 0
        name = f"timelines/76/{rev}.npz"
        sha = t.save(self.root/name)
        c.execute("INSERT INTO match_video_runs VALUES("+",".join("?"*20)+",CURRENT_TIMESTAMP)",
                  (76,rev,"test","local_file","src","roster","key","3","lg","S20","2026-01-03",
                   11,9,9,2,name,sha,.1,"PUBLISHED",canonical(dict(orientation=0))))
        c.execute("INSERT INTO video_active VALUES(76,?)",(rev,))
        c.execute("INSERT INTO video_events VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("s",76,rev,1,7,0,792,0,"shot","success","goal","{}"))
        c.execute("INSERT INTO video_event_values(event_id,xg,xa) VALUES('s',.257,.257)")
        for uid,duty,j in ((203,"actor",0),(77,"provider",1),(56,"keeper",11)):
            c.execute("INSERT INTO video_participants VALUES(?,?,?,?,?,?,?)",(76,rev,uid,j//11,"ST","ST",1))
            proof = dict(track_start=0,track_end=12)
            if uid == 203:
                proof.update(identity_start=2,identity_end=5)
            c.execute("INSERT INTO video_credits VALUES(?,?,?,?,?,?,?,?,?,?)",
                      ("s",uid,duty,j,1,.97,2,"test",canonical(proof),int(uid==56)))
        c.commit()

    def export(self):
        with patch("siege_engine.export.context",return_value=self.ctx):
            result = standalone(self.c,self.root,76,self.rev)
        page = Path(result["file"]).read_text(encoding="utf-8")
        payload = json.loads(page.split("const d=",1)[1].split(";\n",1)[0])
        return page,payload

    def test_only_active_proof_and_calibrated_duty_leave_the_library(self):
        original,payload = self.export()
        self.assertNotIn("A<script>",original)
        self.assertNotIn("Withheld",original)
        self.assertNotIn(str(self.root),original)
        self.assertEqual(payload["events"][0][6],[
            ["A<script>&","actor",0,2,5,{"xG":.257},2],["Violet","provider",1,2,3,{"xA":.257},2]])
        self.c.execute("INSERT INTO identity_holds(fixture,uid,report,revision,withheld,author,reason,previous)"
                       " VALUES(76,77,'r',?,1,'test','test',0)",(self.rev,))
        self.c.commit()
        changed,after = self.export()
        self.assertNotIn("Violet",changed)
        self.assertEqual(len(after["events"]),1)
        self.assertEqual(after["events"][0][6],payload["events"][0][6][:1])
        self.c.execute("INSERT INTO identity_holds(fixture,uid,report,revision,withheld,author,reason,previous)"
                       " VALUES(76,77,'r',?,0,'test','test',1)",(self.rev,))
        self.c.commit()
        self.assertEqual(self.export()[0],original)
        self.c.execute("DROP VIEW active_video_values")
        self.c.commit()
        self.assertEqual([p[5] for p in self.export()[1]["events"][0][6]],[{},{}])

    @unittest.skipUnless(shutil.which("node"),"JavaScript runtime not installed")
    def test_offline_script_separates_disputes_gaps_identity_and_clocks(self):
        page,_ = self.export()
        script = page.split("<script>",1)[1].split("</script>",1)[0]
        harness = r"""
const assert=require("node:assert/strict"), nodes=new Map();
let circles=[];
const pen=new Proxy({arc(x,y,r){circles.push(r)}},{get:(obj,key)=>obj[key]||(()=>{})});
function element(){return {children:[],classList:{add(){},remove(){}},append(...a){this.children.push(...a)},getContext(){return pen}}}
const document={createElement:element,getElementById(id){if(!nodes.has(id))nodes.set(id,element());return nodes.get(id)}};
"""
        assertions = r"""
assert.equal(t[0],0);
const tm=el("events").children[0].children[0];
assert.equal(tm.textContent,"0:00");
assert.equal(tm.children[0].textContent,"Match 13:12");
function rings(n){circles=[];go(n);return circles.filter(r=>r===1.51).length}
assert.equal(rings(1),0);
assert.equal(rings(2),2);
assert.equal(rings(3),0);
assert.match(el("status").textContent,/Ball disputed/);
assert.equal(rings(4),1);
assert.match(el("status").textContent,/Flight 1\.7 m/);
assert.equal(rings(5),0);
el("gap").onclick();
assert.equal(tick,8);
assert.match(el("status").textContent,/1 unseen/);
el("next").onclick();assert.equal(tick,9);
el("prev").onclick();assert.equal(tick,8);
go(11);assert.equal(el("status").textContent,"Outside active play");
"""
        run = subprocess.run([shutil.which("node"),"-"],input=harness+script+assertions,
                             text=True,encoding="utf-8",capture_output=True,timeout=10)
        self.assertEqual(run.returncode,0,run.stderr[-1500:])
