"""An entry in an active press must be decided before the next holder."""
from dataclasses import replace
import unittest

import numpy as np

from siege_engine.scouting import duels
from siege_engine.scouting.contact import Trace
from siege_engine.scouting.events import Event, FAILURE
from .test_contacts import analyser,example


def close(reverse=False):
    a,_=example()
    a.xy[:,0]=[53.,12.]
    a.xy[0,0]=[52.1,11.6]
    a.xy[:,22]=[53.5,11.7]
    a.xy[0,22]=[53.,11.7]
    a.xy[:,12]=[54.7,9.3]
    a.xy[0,12]=[54.9,8.]
    # The second marker trails the carrier, well away from the ball.
    a.xy[:,13]=[51.1,11.8]
    a.xy[0,13]=[50.,10.6]
    a.xy[2:,12]=[54.2,11.5]
    a.xy[2:,22]=[54.,11.5]
    a.xy[3:,0]=[52.8,12.4]
    a.xy[3:,22]=a.xy[3:,12]
    if reverse:
        a.xy[:]=[105.,68.]-a.xy
    v=analyser(a)
    if reverse:
        v.identity.direction[:]=-1
    n=len(a.pts)*5
    v.trace=Trace(np.full(n,-1),np.full((n,2),np.nan),np.arange(n)/30.)
    v.trace.owner[[5,7]]=0
    v.trace.ball[[5,7]]=a.xy[1,22]
    return v


class PressTests(unittest.TestCase):
    def test_isolated_challenge_from_the_front_needs_no_post_entry_touch(self):
        for reverse in (False,True):
            v=close(reverse)
            def read():
                return next(duels._entries(v,v.track.supported))
            before=read()
            self.assertEqual((before.start,before.defender,before.entry,before.wide),
                             (1,12,"pressing_challenge",True))
            v.direct[2:]=False
            v.trace.owner[8:]=13
            self.assertEqual(read(),before)

    def test_missing_and_competing_evidence_never_start_this_challenge(self):
        for reason in ("foot","competing","stationary","unmeasured","second","cover","missing","clock"):
            with self.subTest(reason=reason):
                v=close()
                if reason=="foot":
                    v.trace.owner[5]=-1
                elif reason=="competing":
                    v.trace.owner[6]=13
                elif reason=="stationary":
                    v.xy[0,0]=v.xy[1,0]
                    v.xy[0,22]=v.xy[1,22]
                elif reason=="unmeasured":
                    v.direct[1,13]=False
                elif reason=="second":
                    v.xy[1,13]=v.xy[1,22]
                elif reason=="cover":
                    v.last_duel[0,13]=0
                elif reason=="missing":
                    v.direct[1,12]=False
                elif reason=="clock":
                    ts=v.trace.timestamps.copy()
                    ts[5]=np.nan
                    v.trace=replace(v.trace,timestamps=ts)
                self.assertFalse(any(p.start==1 and p.entry=="pressing_challenge"
                                     for p in duels._entries(v,v.track.supported)))

    def test_a_release_prevents_an_interception_from_becoming_a_duel_win(self):
        v=close()
        v.events.append(Event("pass",1,3,0,FAILURE,"interception"))
        duels.annotate(v)
        duel=next(e for e in v.events if e.kind=="duel")
        self.assertEqual((duel.outcome,duel.reason),("unresolved","ball_released"))
