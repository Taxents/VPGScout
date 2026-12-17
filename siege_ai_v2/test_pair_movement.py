from unittest import TestCase
from .pair_movement import measure


def passage(speed, gap, rival):
    return [dict(team=[[4,60+i*speed,50,1,.95]],
                 other=[[60+gap+i*rival,50,8]]+[[150+6*k,85,k] for k in range(7)])
            for i in range(7)]


class PairMovement(TestCase):
    def test_compare_displacements(self):
        for speed,gap,rival,kind in [(-2,6,0,'Gained separation'),
                                     (2,14,0,'Closed on opponent'),(2,7,2,'Moved together')]:
            frames=passage(speed,gap,rival)
            result=measure(frames,4,0,6,6)
            self.assertEqual(result['kind'],kind)
            self.assertEqual(result['opponent'],8)
            self.assertFalse(result['action_eligible'])
            for row in frames:
                for p in row['other']:
                    p[0],p[1]=222-p[0],128-p[1]
                for p in row['team']:
                    p[1],p[2]=222-p[1],128-p[2]
            self.assertEqual(measure(frames,4,0,6,6),result)

    def test_crossing_dropout_switch_and_ambiguous_nearest(self):
        for i,k,p in [(3,'other',[72,50,9]),(0,'other',[53,50,9]),
                      (4,'other',[121,61,8]),(2,'team',[4,67,50,1,.9])]:
            frames=passage(2,7,2)
            frames[i][k].append(p)
            self.assertIsNone(measure(frames,4,0,6,6))
        for index,value in [(3,2),(4,.55)]:
            frames=passage(2,7,2)
            frames[4]['team'][0][index]=value
            self.assertIsNone(measure(frames,4,0,6,6))
        frames=passage(2,7,2)
        frames[4]['other'][0][2]=9
        self.assertIsNone(measure(frames,4,0,6,6))

    def test_no_credit_for_opponent_moving_away(self):
        self.assertIsNone(measure(passage(0,6,2),4,0,6,6))
        self.assertIsNone(measure(passage(2,7,2),4,0,3,6))

