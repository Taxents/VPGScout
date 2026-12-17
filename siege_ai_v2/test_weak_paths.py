import unittest
import numpy as np
from .solo_radar import build
from .test_solo_radar import frame


class WeakPaths(unittest.TestCase):
    def setUp(self):
        self.rows=[frame(i) for i in range(60)]
        for row in self.rows:
            row[:,0]=frame(0)[:,0]
            row[0,6:8]=[11,225]
        for row in self.rows[19:29]:row[0,2]=89
        self.live=[True]*60

    def read(self,cuts=()):
        return build(self.rows,self.live,cuts)

    def test_sustained_low_scores(self):
        result=self.read()
        self.assertEqual(result['stats'][0]['peak_links'],1)
        for group in result['frames'][19:29]:
            self.assertEqual([p for p in group[0] if not p[3]],[[25,35,0,0]])
        self.assertEqual(build(self.rows,self.live,[],refine=False)['stats'][0]['interpolated'],0)

    def test_boundaries(self):
        self.assertEqual(self.read([25])['stats'][0]['peak_links'],0)
        self.live[22]=False
        self.assertEqual(self.read()['stats'][0]['peak_links'],0)

    def test_ambiguous_peaks(self):
        self.rows[24]=np.vstack([self.rows[24],self.rows[24][0]])
        self.assertEqual(self.read()['stats'][0]['peak_links'],0)

    def test_absence(self):
        for row in self.rows[21:25]:row[0,2]=0
        self.assertEqual(self.read()['stats'][0]['peak_links'],0)

    def test_reject_conflicting_flanks(self):
        for row in self.rows[29:]:row[0,6]=5
        self.assertEqual(self.read()['stats'][0]['peak_links'],0)
        for row in self.rows[19:28]:row[0,2]=240
        self.assertEqual(self.read()['stats'][0]['interpolated'],0)

    def test_estimates_cannot_validate_ball(self):
        for i,row in enumerate(self.rows):
            row[1,2]=240
            row[3:10,2]=0
            row[17:,3]=0
            row[19,4]=240
            if i<19 or i>=29:row[3:10,2]=240
        # The unsupported layout gate requires enough other live samples.
        for i,row in enumerate(self.rows):
            if i<19 or i>=29:row[17:,3]=240
        result=self.read()
        self.assertEqual(result['ball'][19:29],[None]*10)


    def test_two_displaced_readings_veto_straight_line(self):
        from .weak_paths import contradicted
        proposed={1:(30,40,0),2:(31,40,0)}
        self.assertTrue(contradicted([[],[(30,43,90)],[(31,43,85)]],proposed))
        self.assertFalse(contradicted([[],[(30,43,90)],[(31,37,85)]],proposed))
        self.assertFalse(contradicted([[],[],[(31,43,85)]],proposed))

    def test_second_reader_only_on_unclaimed_paths(self):
        for row in self.rows[19:29]:row[0,2]=0
        extra=[np.empty((0,3),np.uint8) for row in self.rows]
        for i in range(19,29):extra[i]=np.array([[25,35,220]],np.uint8)
        out=build(self.rows,self.live,[],extra=extra)
        self.assertEqual(out['stats'][0]['peak_links'],1)
        self.assertEqual(out['stats'][0]['extended'],0)
        self.assertEqual(out['stats'][0]['interpolated'],10)
        self.assertEqual(self.read()['stats'][0]['peak_links'],0)
        self.assertEqual(build(self.rows,self.live,[23],extra=extra)['stats'][0]['peak_links'],0)
        for row in self.rows[29:]:row[0,6]=5
        self.assertEqual(build(self.rows,self.live,[],extra=extra)['stats'][0]['peak_links'],0)

    def test_primary_centre_kept(self):
        from .weak_paths import corroborate
        original=[[(25,35,75)]]
        merged=corroborate(original,[np.array([[26,35,224],[50,35,161],[80,35,225]])])
        self.assertEqual(merged,[[(25,35,75),(80,35,225)]])
        self.assertEqual(original,[[(25,35,75)]])

