"""An account's repeated word may vote on club orientation without naming an action."""
from unittest import TestCase

import numpy as np

from siege_engine.scouting.attribution import Cue,tracklets
from siege_engine.scouting.recognition import _orientation
from siege_engine.scouting.side_evidence import _display_clubs
from siege_engine.tracking.timeline import CAMERA,CUT,ESTIMATE,LIVE,STOP,Timeline


class DisplayClubTests(TestCase):
    def setUp(self):
        tr=self.tr=Timeline.empty(9,np.arange(901),(1,6))
        tr.flags[:]=LIVE
        tr.source[:,11]=CAMERA
        tr.xy[:,11]=(63,32)
        tr.flags[120]|=CUT
        tr.flags[450]|=CUT
        self.ticks=[6,10,223,671,673]
        self.hits=[(Cue(11,7,t,"display_name",.91,False,True),0,
                    dict(kind="display_name",q=.97,neural=True,votes=1)) for t in self.ticks]
        self.proof={7:[set(),set(self.ticks)]}

    def ballots(self,against=()):
        return dict(_display_clubs(self.tr,tracklets(self.tr),self.hits,self.proof,against))

    def test_exact_display_votes_for_team_only(self):
        self.assertEqual(self.ballots(),self.proof)
        owners={1:0,2:0,7:1}
        episodes={(uid,uid):{t:Cue(uid,uid,t,"handle") for t in (0,2)} for uid in (1,2)}
        groups=tracklets(self.tr)
        for c,_,_ in self.hits:
            episodes.setdefault((7,groups[c.tick,c.slot]),{})[c.tick]=c
        self.assertIsNone(_orientation(episodes,owners,[0,0])[0])
        winner,cues,proof=_orientation(episodes,owners,[0,0],self.ballots())
        self.assertEqual((winner,proof["shirt_votes"]),(0,[1,0]))
        self.assertEqual({q.uid for q in cues},{1,2})
        self.assertIsNone(_orientation(episodes,owners,[0,1],self.ballots())[0])
        self.proof[7][1].remove(223)
        self.assertIsNone(_orientation(episodes,owners,[0,0],self.ballots())[0])

    def test_foot_loss_cut_or_stoppage_breaks_a_repeated_word(self):
        self.tr.source[7,11]=ESTIMATE
        self.assertEqual(self.ballots(),{})
        self.tr.source[7,11]=CAMERA
        self.tr.flags[7]|=STOP
        self.assertEqual(self.ballots(),{})
        self.tr.flags[7]=LIVE|CUT
        self.assertEqual(self.ballots(),{})

    def test_one_long_fragment_is_not_two_independent_exposures(self):
        self.tr.flags[:]=LIVE
        self.assertEqual(self.ballots(),{})
        self.tr.flags[120]|=CUT
        self.assertEqual(self.ballots(),self.proof)
        self.proof[7][1].remove(10)
        self.assertEqual(self.ballots(),{})

    def test_conflicting_club_and_other_account_are_vetoes(self):
        self.assertFalse(self.ballots({7}))
        self.hits.append((Cue(11,8,7,"handle"),0,{}))
        self.assertFalse(self.ballots())
        self.hits[-1]=(Cue(3,7,700,"handle"),0,{})
        self.assertFalse(self.ballots())

    def test_no_inferred_votes_from_other_labels_or_ineligible_images(self):
        for bad in (dict(neural=False),dict(kind="shirt"),dict(q=.93999),
                    dict(paired=True),dict(conflict=True)):
            with self.subTest(bad=bad):
                row=self.hits[0][-1]
                old=row.copy()
                row.update(bad)
                self.assertFalse(self.ballots())
                row.clear()
                row.update(old)
