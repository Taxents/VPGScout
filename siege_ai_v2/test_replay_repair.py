import unittest
from .replay_repair import isolated,repair
from .desktop_motion import paired_playback


class RepairTest(unittest.TestCase):
    def test_isolated_requires_opposing_flanks(self):
        a=(2,100,60,.93)
        b=(18,104,60,.95)
        mid=(10,102,70,.85)
        pool={i:[(i,100+(i-2)/4,60,.96)] for i in range(3,18)}
        pred,_=isolated(a,mid,b,pool,24)
        self.assertEqual(pred[10],[102.,60.])
        self.assertIsNone(isolated(a,mid,b,{t:p for t,p in pool.items() if t<10},24))
        self.assertIsNone(isolated(a,(10,102,61,.96),b,pool,24))
        pool[11].append((11,102,70,.9))
        self.assertIsNone(isolated(a,mid,b,pool,24))

    def test_observed_spike_between_adjacent_samples(self):
        import numpy as np
        tr=dict(frames=[dict(team=[[6,100,v,3,.94]]) for v in (60,66,60)],start=22,fps=6)
        d=dict(live=[True]*3,offset=22,fps=6,cuts=[])
        peak=np.array([[100,60,250,0,0,0,6,240,7,2,0,0,0]],dtype=np.uint8)
        rows=[peak]*12
        def trial():
            m=dict(analysis_eligible=False,boundaries=[],fills={},marker_conflicts={},spans=[],counts={})
            return repair(tr,d,rows,m,set())
        self.assertEqual(trial()[1][0][1:3],[100.,60.])
        self.assertEqual(tr['frames'][1]['team'][0][2],66)
        d['cuts']=[2]
        self.assertFalse(trial())
        d['cuts']=[]
        tr['frames'][1]['team'][0][2]=64
        self.assertFalse(trial())

    def test_timeline_guards(self):
        self.assertRaises(ValueError,repair,{}, {},[],dict(analysis_eligible=True),set())
        tr=dict(frames=[dict(team=[])],start=22,fps=6)
        d=dict(live=[True],offset=21,fps=6)
        self.assertRaises(ValueError,repair,tr,d,[None]*4,dict(analysis_eligible=False),set())
        base=dict(track_key='one',analysis_eligible=False)
        data=dict(tracking=tr,track_key='two',motion=base)
        self.assertIsNone(paired_playback(data,[True],[None]*2))
        self.assertIs(data['motion'],base)


    def test_joint_missing_desktop_anchor(self):
        from .desktop_motion import export
        from .radar_world import meters
        from io import BytesIO
        import json
        class Source(BytesIO):
            def read_bytes(self):return self.getvalue()
        frames=[dict(t=i/6,vis=True,h=[]) for i in range(10)]
        for i in (0,9):frames[i]['h']=[[i,*meters(100,60,False),False,'rb']]
        source=Source(json.dumps(dict(source=dict(match_id=1,url='https://www.twitch.tv/videos/1',offset_s=0),
            fps=6,frames=frames,rotated_frames=[],run_id='test')).encode())
        tr=dict(side=0,start=0,fps=6,frames=[dict(team=[[4,100,60,16 if i<9 else 18,
            .9 if i in (0,5,9) else 0]]) for i in range(10)])
        data=dict(match_id=1,vod='1',tracking=tr,track_key='a',disputed_tracks=[])
        prior=dict(method='paired radar',key=[4,16],end_segment=16,left=0,right=5,camera_match=[1,2,3,4])
        joint=dict(method='joint camera radar',key=[4,16],end_segment=18,left=5,right=9,
            first_fill=6,last_fill=8,marked=[6,8])
        m=dict(track_key='a',analysis_eligible=False,boundaries=[],fills={},spans=[prior,joint])
        self.assertEqual(export(source,data,m)['joint'][0]['start'],0)
        for field,value in [('camera_match',[1,3,4]),('end_segment',17),('left',1)]:
            m['spans']=[{**prior,field:value},joint]
            self.assertFalse(export(source,data,m)['joint'])
        m['spans']=[prior,joint]
        m['boundaries']=[3]
        self.assertFalse(export(source,data,m)['joint'])


    def test_following_anchor_needs_support_and_space(self):
        from .desktop_motion import export
        from .radar_world import meters
        import json
        class Source:
            def read_bytes(self):return json.dumps(world).encode()
        frames=[dict(t=i/6,vis=True,h=[]) for i in range(13)]
        for i in (0,12):frames[i]['h']=[[i,*meters(100,60,False),False,'rcb']]
        world=dict(source=dict(match_id=1,url='https://www.twitch.tv/videos/1',offset_s=0),
            fps=6,frames=frames,rotated_frames=[],run_id='test')
        tr=dict(side=0,start=0,fps=6,frames=[dict(team=[[6,100,60,2 if i<8 else 3,
            .9 if i in (0,8,12) else 0]]) for i in range(13)])
        data=dict(match_id=1,vod='1',tracking=tr,track_key='a',disputed_tracks=[])
        link=dict(method='sensor handoff',key=[6,2],end_segment=3,left=0,right=8,
            camera_match=[1,2,3,4],following=[8,9,10,12])
        m=dict(track_key='a',analysis_eligible=False,boundaries=[],fills={},spans=[link])
        def result():return export(Source(),data,m)['spans']
        self.assertEqual(len(result()[0]['points']),13)
        m['boundaries']=[10]
        self.assertFalse(result())
        m['boundaries']=[]
        frames[10]['h']=[[99,*meters(100,60,False),False,'other']]
        self.assertFalse(result())
        frames[10]['h']=[]
        link['following']=[8,9,12]
        self.assertFalse(result())

