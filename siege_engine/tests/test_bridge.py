"""A newly observed label can describe only an existing measurable legacy foot."""
from types import SimpleNamespace
from unittest import TestCase

import numpy as np

from siege_engine.validation import bridge
from siege_engine.validation.recapture import Capture
from siege_engine.vision.observations import Observations


class BridgeTests(TestCase):
    def setUp(self):
        n = 24
        obs = Observations.empty(7,n,(1,30),origin_pts=0)
        obs.pts[:] = np.arange(n*5)
        obs.live[:] = True
        fresh = np.zeros((32,7),np.float32)
        fresh[:7] = [400,260,30,.97,43,91,124]
        fresh[:7,0] += 40*np.arange(7)
        obs.bodies[:] = fresh
        crops = dict(tick=np.array([4,6,8,6]),xy=np.full((4,2),[400,211]),
                     style=np.ones(4,int),paired=np.zeros(4,bool))
        self.capture = Capture("",dict(rate=[30,1]),obs,crops)
        self.rows = [dict(index=i,uid=77,kind="handle",registered=True,identical=True,
                          ctc_min=-.24,q=.95) for i in range(4)]
        self.track = tr = SimpleNamespace(blocked=np.zeros(n,bool),boundaries=np.zeros(n,bool),
                    camera=np.full((n,6),.2),direct=np.ones((n,22),bool),source=np.zeros((n,22),int),
                    xy=np.full((n,22,2),[100.,70.]))
        tr.xy[:,0] = [40.,20.]
        eye = SimpleNamespace(index=np.ones((n,22),int),at=lambda t,j:None,credits={})
        self.bank = b = SimpleNamespace(track=tr,identity=eye,good=np.ones(n,bool),
               roster={77:dict(side=0),88:dict(side=0)},blocked=set(),source={},cues=[],
               timestamps=(np.arange(n*5)-2)/30.,bodies=np.zeros((n*5//2,32,7),np.float32),
               xy=np.full((n,22,2),[700,390],np.float32),height=np.full((n,22),30/1.8))
        b.xy[:,:7] = fresh[:7,:2]
        for t in (4,6,8):
            k = (5*t+2)//2
            b.bodies[k-1:k+2] = fresh
            b.bodies[k-1,:7,0] -= 4
            b.bodies[k+1,:7,0] += 4

    def audit(self):
        rows = bridge.readings(self.capture,self.rows,self.bank.roster)
        return bridge.inspect(self.capture,rows,self.bank)

    def approved(self):
        return bridge.repeated(self.bank,self.audit(),board=True)

    def test_positions_from_signed_pixels_and_never_fill_between_exposures(self):
        audit = self.audit()
        self.assertEqual(audit["counts"]["duplicate"],1)
        self.assertEqual([r["t"] for r in self.approved()],[4,6,8])
        self.assertEqual(bridge.repeated(self.bank,audit,board=False),[])
        self.assertFalse(bridge.repeated(self.bank,audit,board=1))
        self.assertEqual(len(self.rows),4)
        self.rows.pop(0)
        self.assertFalse(self.approved())

    def test_missing_foot_or_shot_cannot_bridge_two_episodes(self):
        self.track.direct[7,0] = False
        self.assertFalse(self.approved())
        self.track.direct[7,0] = True
        self.bank.identity.index[7:,0] += 22
        self.assertFalse(self.approved())
        self.bank.identity.index[7:,0] -= 22
        self.capture.observations.cut[5] = True
        self.assertFalse(self.approved())

    def test_each_body_and_account_must_remain_unique(self):
        self.rows[3]["uid"] = 88
        self.assertFalse(self.approved())
        self.rows[3]["uid"] = 77
        self.bank.identity.credits[5,1] = SimpleNamespace(uid=77)
        self.assertFalse(self.approved())
        self.bank.identity.credits.clear()
        self.track.xy[7,5] = self.track.xy[7,0]+.5
        self.assertFalse(self.approved())

    def test_opposing_side_withdrawn_or_preexisting_other_actor_vetoes(self):
        self.bank.roster[77]["side"] = 1
        self.assertFalse(self.approved())
        self.bank.roster[77].update(side=0,withheld=True)
        self.assertFalse(self.approved())
        self.bank.roster[77]["withheld"] = False
        self.bank.identity.at = lambda t,j:SimpleNamespace(uid=88) if t==4 else None
        self.assertFalse(self.approved())

    def test_fresh_or_archived_conflict_is_never_overruled_by_more_reader_votes(self):
        self.capture.observations.reads[:] = [dict(tick=6,uid=88,x=401,y=211,votes=2,q=.93)]
        self.assertFalse(self.approved())
        self.capture.observations.reads.clear()
        self.bank.source[6] = [dict(conflict=False,x=401,y=211,exact=None,candidate=88)]
        self.assertFalse(self.approved())

    def test_unregistered_spelling_requires_teacher_confirmation_or_prior_exact(self):
        for row in self.rows:
            row.update(kind="display_name",registered=False)
        self.assertFalse(self.approved())
        self.capture.observations.reads[:] = [dict(tick=t,x=400,y=211,uid=77,votes=2,q=.91) for t in (4,6,8)]
        self.assertEqual(len(self.approved()),3)
        self.capture.observations.reads[0]["votes"] = 1
        self.assertFalse(self.approved())
        self.bank.source[4] = [dict(conflict=False,x=401,y=211,exact=77,candidate=None)]
        self.assertEqual(len(self.approved()),3)

    def test_invalid_claims_are_refused_instead_of_rounded_or_repaired(self):
        for field,value in (("x",77),("uid",999),("index",-1),("index",False),("q",.89),
                            ("kind","shirt"),("registered",1),("ctc_min",float("nan"))):
            with self.subTest(field=field,value=value),self.assertRaises(ValueError):
                bridge.readings(self.capture,[{**self.rows[0],field:value}],self.bank.roster)
        with self.assertRaises(ValueError):
            bridge.readings(self.capture,self.rows+self.rows[:1],self.bank.roster)
        self.capture.crops["paired"][1] = True
        with self.assertRaises(ValueError):
            self.audit()
