import unittest
from collections import Counter,defaultdict
import numpy as np
import cv2
from .field_registration import fit_lines,DEFAULT
from .pixel_evidence import accept_camera,accept_hud,restore_hud
from .pitch_first import Scene,register
from .pitch_inputs import add_peer
from .coverage import FrameStore
from .trajectory_learning import fit,forecast
from .temporal_ball import features


def blank(n):
    return Scene([[[],[]] for _ in range(n)],[[[],[]] for _ in range(n)],
                 [None]*n,[None]*n,[True]*n,set(),DEFAULT,peer=defaultdict(list))


class NativeVision(unittest.TestCase):
    def test_persistent_overlay_does_not_hide_moving_ball(self):
        from .second_camera import temporal_selection
        peaks={i:[[775,39,.99],[400+i*3,200,.91]] for i in range(60)}
        selected=temporal_selection(peaks,[True]*60,set())
        self.assertEqual(selected[30][:2],[490,200])
        self.assertFalse(any(p and p[0]==775 for p in selected))

    def test_two_independent_trackers_recover_primary_blackout(self):
        from .dual_tracking import combine
        n=48
        primary=blank(n)
        other=blank(n)
        for t in range(n):
            for scene in (primary,other):
                scene.radar[t]=[[[22+12*k+t,28+55*s+9*(k%2),k] for k in range(11)] for s in (0,1)]
                scene.radar_ball[t]=[55+t,50]
            if 18<=t<=22:
                primary.radar[t]=[[],[]]
                primary.radar_ball[t]=None
        (groups,ball,*_),stats=combine(primary,other)
        self.assertGreater(stats["trusted_ticks"],40)
        self.assertTrue(all(len(g[20])==11 and all(p[3]==3 for p in g[20]) for g in groups))
        self.assertEqual(ball[20],[75,50,3])
        for row in other.radar:row.reverse()
        _,stats=combine(primary,other)
        self.assertFalse(stats["trusted_ticks"])

    def test_wrong_camera_binding(self):
        from .second_camera import bound
        review=dict(id=7,vod="1",start=0,frames=[{}])
        payload=dict(mid=7,primary="1",vod="1",start=0,rows={},fps=6)
        with self.assertRaises(ValueError):bound(payload,review)
        with self.assertRaises(ValueError):bound(dict(payload,vod="2",start=2),review)

    def test_circle_without_radar_and_reject_stripes(self):
        image=np.full((540,960,3),(46,130,80),np.uint8)
        cv2.line(image,(480,48),(480,460),(230,240,240),2)
        self.assertIsNone(fit_lines(image))
        a=np.linspace(0,2*np.pi,240)
        u=9.15*np.cos(a)*194/105/.095
        v=9.15*np.sin(a)*106/68/.095*DEFAULT["ratio"]
        pts=np.array([480+u/(1-.0011*v),270+v/(1-.0011*v)]).T.round().astype(np.int32)
        cv2.polylines(image,[pts],True,(220,220,220),2)
        fit0=fit_lines(image)
        self.assertIsNotNone(fit0)
        self.assertEqual(fit0[2],"circle")
        self.assertLess(np.linalg.norm(fit0[1]-[111,64]),1.5)
        scene=blank(3)
        accept_camera(scene,{},dict.fromkeys([0,1],fit0),Counter())
        self.assertEqual(register(scene)[0][2],-1)
        scene.cuts={1}
        accept_camera(scene,{},dict.fromkeys([0,1],fit0),Counter())
        self.assertFalse(scene.lines)

    def test_temporal_recovery_without_replacing_primary_or_crossing_cut(self):
        scene=blank(7)
        scene.cuts={1}
        scene.camera_ball[2]=[1,2,.8]
        scene.flight={3}
        peaks={i:[[200+4*i,205,.90]] for i in range(7)}
        peaks[4].append([45,160,.87])
        peaks[5]=[[460,454,.99]]
        accept_camera(scene,peaks,{},Counter())
        self.assertIsNone(scene.camera_ball[0])
        self.assertEqual(scene.camera_ball[1],peaks[1][0])
        self.assertEqual(scene.camera_ball[2],[1,2,.8])
        self.assertEqual(scene.camera_ball[3:6],[None]*3)

    def test_native_spool_and_feature_shape(self):
        store=FrameStore()
        store.native=FrameStore()
        raw=np.full((1080,1920,3),80,np.uint8)
        store.native.append(raw)
        self.assertEqual(restore_hud(raw).shape,(128,224,3))
        self.assertEqual(features(raw,raw,raw).shape,(1080,1920,5))
        native=store.native
        store.close()
        self.assertTrue(native.data.closed)

    def test_peer_outage_requires_two_clock_anchors(self):
        scene=blank(11)
        pts=[[30+10*k,50,250] for k in range(6)]
        peer={i:[pts,[]] for i in range(11)}
        scene.radar[1][0]=scene.radar[9][0]=pts
        add_peer(scene,peer)
        self.assertEqual(len(scene.peer[5,0]),6)
        scene.peer.clear()
        scene.cuts={5}
        add_peer(scene,peer)
        self.assertFalse(scene.peer.get((5,0)))

    def test_radar_enhancement_requires_time_and_team_agreement(self):
        scene=blank(4)
        pts=[[30+10*k,50,k] for k in range(5)]
        for t in (0,1,3):scene.radar[t][0]=pts.copy()
        raw=[[p[0],p[1],230,0,0] for p in pts]+[[95,50,240,0,0],[59,63,0,0,255]]
        accept_hud(scene,dict.fromkeys(range(4),raw),Counter())
        self.assertEqual(len(scene.radar[0][0]),6)
        self.assertEqual(len(scene.radar[3][0]),5)
        self.assertEqual(scene.radar_ball[1],(59,63))
        self.assertFalse(scene.radar_ball[2])

    def test_motion_learning_uses_only_measured_segments(self):
        rows=[dict(live=True,cut=i%100==0,team=[[k,20+i%100,20+6*k,1,i//100] for k in range(8)])
              for i in range(1800)]
        models=fit(rows,"team",Counter())
        self.assertTrue(models)
        pts={i:[20+i,30] for i in range(20)}
        xy,_=forecast(pts,22,19,models,False)
        self.assertAlmostEqual(xy[0],42,delta=.1)
        for row in rows:
            for p in row["team"]:p[3]=2
        self.assertFalse(fit(rows,"team",Counter()))
