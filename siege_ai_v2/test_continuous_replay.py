import unittest
from copy import deepcopy
from .continuous_replay import complete, BRIDGE, FORECAST, REFERENCE
from .check_pitch_first import counts


def fixture(n):
    def group(t,y):
        return [[k,20+13*k+t,y,4,0] for k in range(11)]
    return [dict(team=group(t,30),other=group(t,70),ball=[50+t,60,1],live=True,
                 cut=False,supports={"team":{},"other":{}}) for t in range(n)]


class ContinuousReplay(unittest.TestCase):
    def test_role_conflict_keeps_player_visible_and_records_original_symbol(self):
        from .build_pitch_first import stabilize_roles
        frames=fixture(6)
        p,q=frames[2]["team"][2:4]
        p[0],q[0]=q[0],p[0]
        frames[2]["supports"]["team"]={"2":[8],"3":[9]}
        self.assertEqual(stabilize_roles(frames,tuple(range(11))),2)
        self.assertEqual(frames[2]["disputed_roles"],{"2":3,"3":2})
        self.assertEqual(len(frames[2]["team"]),11)
        self.assertEqual(frames[2]["supports"]["team"][str(p[0])],[9])

    def test_goal_area_recovery_requires_same_runner_at_both_ends(self):
        frames=fixture(30)
        for i,f in enumerate(frames):
            f["team"][0][1:3]=[16+i*.1,64]
            f["ball"]=None if 0<i<29 else [16+i*.1,64,1]
        complete(frames)
        self.assertEqual(frames[15]["ball"],[17.5,64,FORECAST])
        self.assertEqual(frames[15]["goal_area"][:2],["team",0])

    def test_restart_shape_does_not_turn_blackout_into_observation(self):
        frames=fixture(26)
        for i,f in enumerate(frames):
            f["ball"]=None if i<25 else [111,64,1]
        complete(frames)
        self.assertEqual(frames[1]["ball"][2],REFERENCE)
        self.assertNotIn("restart",frames[1])

    def test_stationary_thrower_has_anchored_estimate(self):
        frames=fixture(30)
        for i,f in enumerate(frames):
            f["team"][3][1:3]=[60,10]
            f["ball"]=None if 0<i<29 else [60,13,1]
        complete(frames)
        self.assertEqual(frames[15]["ball"],[60,11,FORECAST])
        self.assertEqual(frames[15]["touchline"][:2],["team",3])
        self.assertEqual(frames[15]["supports"]["ball"],[0,29])

    def test_isolated_peer_cannot_steal_a_player_slot(self):
        frames=fixture(13)
        frames[6]["team"][5]=[5,160,103,3,7]
        complete(frames)
        self.assertEqual(frames[6]["team"][5][1:4],[91,30,BRIDGE])
        self.assertEqual(frames[6]["supports"]["team"]["-105"],[5,7])

    def test_ball_gap_needs_observed_play_for_long_bridge(self):
        frames=fixture(24)
        for f in frames[1:-1]:f["ball"]=None
        frames[0]["ball"]=[46,30,1]
        frames[-1]["ball"]=[69,30,1]
        complete(frames)
        self.assertEqual(frames[12]["ball"],[58,30,BRIDGE])

    def test_radar_recovery_does_not_transfer_an_identity(self):
        frames=fixture(9)
        del frames[4]["team"][5]
        radar={k:[[] for _ in frames] for k in ("team","other")}
        radar["team"][4]=[[89,30,5]]
        complete(frames,radar)
        self.assertEqual(frames[4]["team"][5][1:4],[89,30,1])
        self.assertLess(frames[4]["team"][5][0],0)

    def test_masked_whole_pitch(self):
        frames=fixture(18)
        for f in frames[2:-2]:
            f.update(team=[],other=[],ball=None)
        before=deepcopy(frames)
        stats=complete(frames)
        self.assertEqual(stats["without_forecast_or_reference"],18)
        self.assertEqual(counts(frames)["all23_no_estimates"],4)
        for i,f in enumerate(frames):
            for key in ("team","other"):
                self.assertEqual(sorted(p[1] for p in f[key]),[20+13*k+i for k in range(11)])
                self.assertCountEqual([p for p in f[key] if p[3]<5],before[i][key])
                self.assertEqual(len(set(p[0] for p in f[key])),11)
            if not before[i]["ball"]:
                self.assertEqual(f["ball"],[50+i,60,BRIDGE])

    def test_no_interpolation_through_cut_stop_or_inactive_sample(self):
        frames=fixture(12)
        for f in frames[1:-1]:
            f.update(team=[],other=[],ball=None)
        frames[4]["cut"]=frames[8]["cut"]=True
        frames[7]["live"]=False
        frames[9]["stop"]=True
        self.assertEqual(complete(frames)["display_complete"],11)
        self.assertEqual(frames[1]["ball"][2],FORECAST)
        self.assertEqual(frames[4]["ball"][2],REFERENCE)
        self.assertEqual(frames[9]["ball"][2],REFERENCE)
        self.assertFalse(frames[7]["team"] or frames[7]["ball"])
        self.assertTrue(all(p[3]==REFERENCE for p in frames[5]["team"]))
        self.assertTrue(all(p[0]<0 for p in frames[5]["other"]))

    def test_never_synthesize_a_missing_team_or_ball(self):
        frames=fixture(3)
        for f in frames:
            f.update(other=[],ball=None)
        self.assertEqual(complete(frames)["display_complete"],0)
        self.assertTrue(all(not f["other"] and f["ball"] is None for f in frames))

    def test_occluded_player_follows_observed_group(self):
        frames=fixture(12)
        for f in frames[1:]:
            del f["team"][5]
        complete(frames)
        self.assertEqual(frames[10]["team"][5][1:4],[95,30,FORECAST])

    def test_long_blackout_remains_unknown(self):
        frames=fixture(50)
        for f in frames[1:-1]:
            f.update(team=[],other=[],ball=None)
        complete(frames)
        self.assertEqual(frames[20]["team"][0][3],REFERENCE)
        self.assertEqual(frames[20]["ball"][2],REFERENCE)
