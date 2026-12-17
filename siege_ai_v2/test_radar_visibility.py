from unittest import TestCase
from .radar_visibility import visible
from .solo_radar import build
from .test_solo_radar import frame


class Visibility(TestCase):
    def setUp(self):
        self.rows=[frame(i) for i in range(60)]
        self.live=[True]*60
        self.live[15:30]=[False]*15

    def test_isolated_replay(self):
        s=build(self.rows,self.live,[21])
        clips=s['unclassified']
        self.assertEqual([(p['first'],len(p['frames'])) for p in clips],[(15,6),(21,9)])
        for i in range(15,30):
            self.assertEqual(s['frames'][i],[[],[]])
            self.assertIsNone(s['ball'][i])
        self.assertEqual(s['live'],45)
        self.assertFalse(s['analysis_eligible'])
        left,right=[{v[2] for g in p['frames'][0] for v in g} for p in clips]
        self.assertFalse(left&right)
        self.assertLess(max(left|right),0)

    def test_absence_freeze_and_jump(self):
        self.assertFalse(visible([frame(0)]*60,self.live,[]))
        self.rows[19][10:,1]-=25
        self.assertFalse(visible(self.rows,self.live,[]))
        self.rows[19]=frame(0)[:0]
        self.assertFalse(visible(self.rows,self.live,[]))

    def test_unbounded(self):
        for lo,hi in ((0,6),(55,60),(10,35),(10,12)):
            live=[not lo<=i<hi for i in range(60)]
            self.assertFalse(visible(self.rows,live,[]))
        with self.assertRaises(ValueError):visible(self.rows,[],[])

