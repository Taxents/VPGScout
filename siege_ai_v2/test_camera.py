"""Camera ball and control regression checks on isolated inputs and real VPG excerpts."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import numpy as np
from .baseline import LAB
from .ball_path import select
from .ball_data import frames,read
from .camera_stream import CameraStream
from .camera_control import analyze,controller,measure
from .camera_review import merge_events
from .fast_bench import agreement
from .coverage import board_position
from .lineup_report import write_report
from .stage1_calibration import extract_turf_mask,radar_obscures_feet


class CameraTest(unittest.TestCase):
    @unittest.skipUnless((LAB/'gpu-screen.json').exists(),'local first-pass replay')
    def test_quick_scan_replay(self):
        from .pilot_compare import reviewed_changes
        screen=read('gpu-screen.json')
        detail=read('gpu-screen/camera-control.json')
        self.assertEqual(detail['match_id'],screen['match_id'])
        self.assertEqual(detail['model'],screen['camera']['model'])
        self.assertEqual(len(detail['contacts']),5838)
        self.assertEqual(screen['clock_bins'],9)
        self.assertEqual(screen['status'],'review only')
        self.assertEqual(screen['lineup']['status'],'unsupported opening')
        self.assertFalse(any(c['previous_s']<480<=c['timestamp_s'] for c in detail['changes']))
        self.assertEqual(reviewed_changes(read('review.json'),detail['changes'])['matched'],4)

    def test_quick_scan_rejects_bad_fixture(self):
        from .camera_screen import validate_fixture
        people=[dict(uid=i+1,side=i//11) for i in range(22)]
        cov=dict(verified=True,last_score='2-1')
        validate_fixture(cov,'2-1',people,True)
        for updates in (dict(verified=False),dict(last_score='1-1')):
            with self.assertRaises(ValueError):validate_fixture(dict(cov,**updates),'2-1',people,True)
        for roster in (people[:21],people[:-1]+people[:1],people[:-1]+[dict(uid=24,side=0)]):
            with self.assertRaises(ValueError):validate_fixture(cov,'2-1',roster,True)
        with self.assertRaises(ValueError):validate_fixture(cov,'2-1',people,None)

    def test_pass_requires_receiver_control_and_camera_agreement(self):
        from .pass_evidence import audit
        start=dict(player='A',track=10,team='HOME',timestamp_s=1,end_s=2,
                   start_xy=[3,4],end_xy=[7,4],segment=1)
        end=dict(start,player='B',track=12,timestamp_s=3,end_s=3.5,start_xy=[22,4])
        event=dict(category='PASS',action='PASS_GROUND',outcome='COMPLETE',timestamp_s=2,
                   player_username='A',track_id=10,team='HOME',receiver_username='B',
                   start_xy=[7,4],end_xy=[22,4])
        control=[start,end]
        contacts=[None]*10+['HOME']*3+[None]*5+['HOME']*4
        self.assertEqual(audit([event],control,contacts,6)[0],[None])
        self.assertTrue(audit([event],control,[None]*22,6)[0][0])
        self.assertTrue(audit([event],[start,dict(end,segment=2)])[0][0])
        self.assertTrue(audit([event],[start,dict(end,player='C')])[0][0])
        self.assertTrue(audit([event],[start,dict(end,start_xy=[45,15])])[0][0])
        self.assertTrue(audit([event],[start,dict(end,track=10)])[0][0])
        self.assertTrue(audit([event,event],control)[0][1])
        with self.assertRaises(ValueError):audit([event],control,contacts,0)
        loss=dict(event,outcome='INTERCEPTED')
        recovery=dict(end,team='AWAY')
        intercept=dict(category='DEFENSIVE',action='INTERCEPTION',team='AWAY',timestamp_s=3,
                       track_id=12,player_username='B',start_xy=[22,4],outcome='WON')
        self.assertTrue(audit([loss],[start,recovery])[0][0])
        self.assertTrue(all(audit([loss,intercept],[start,recovery],contacts,6)[0]))
        contacts[18:]=['AWAY']*4
        self.assertEqual(audit([loss,intercept],[start,recovery],contacts,6)[0],[None,None])
        self.assertTrue(all(audit([loss,dict(intercept,track_id=15)],[start,recovery])[0]))
        self.assertTrue(all(audit([loss,intercept],[start,dict(recovery,segment=2)])[0]))

    @unittest.skipUnless((LAB/'gpu-student/match_analysis.json').exists(),'local experimental replay')
    def test_real_pass_decisions(self):
        from .pass_evidence import audit
        d=read('gpu-student/match_analysis.json')
        camera=read('gpu-student/camera-control.json')
        reasons,checks=audit(d['events'],d['possession']['control_spells'],camera['contacts'],6)
        self.assertEqual(checks['supported complete'],4)
        self.assertEqual(checks['supported intercepted'],1)
        self.assertEqual(checks['supported won'],1)
        self.assertEqual(checks['insufficient camera contacts'],4)
        self.assertFalse(any(r for e,r in zip(d['events'],reasons) if e['category']=='GOAL'))

    @unittest.skipUnless((LAB/'gpu-student-checked/pass-proposals.json').exists(),'local worker export')
    def test_worker_pass_filter(self):
        import dataclasses,json,shutil
        from .pass_evidence import filter_actions,PASS_TYPES
        from .stage5_spotting import RichMatchEvent
        folder=LAB/'gpu-student-checked'
        run=read('gpu-student-checked/match_analysis.json')
        held=read('gpu-student-checked/pass-proposals.json')['proposals']
        rows=[e for e in run['events'] if e['category'] in PASS_TYPES or e['action']=='INTERCEPTION']+held
        keys={f.name for f in dataclasses.fields(RichMatchEvent)}
        actions=[RichMatchEvent(**{k:e[k] for k in keys}) for e in sorted(rows,key=lambda x:x['timestamp_s'])]
        self.assertEqual(len(actions),423)
        coverage=run['coverage']
        spells=run['possession']['control_spells']
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)
            shutil.copyfile(folder/'camera-control.json',dest/'camera-control.json')
            def replay(offset):
                return filter_actions(actions,spells,coverage,dest,1653934,'replay',offset,6,len(run['frames']))
            with self.assertRaises(ValueError):replay(20)
            result=replay(0)
            report=json.loads((dest/'pass-proposals.json').read_text())
            self.assertTrue(coverage['pass_camera_check'])
            self.assertEqual(report['checks']['insufficient camera contacts'],4)
            self.assertEqual(len(report['proposals']),417)
            self.assertEqual(len(result),6)
            self.assertEqual(sum(e.action=='INTERCEPTION' for e in result),1)
            self.assertTrue(all('review_reason' in item for item in report['proposals']))
            self.assertFalse((dest/'pass-proposals.partial').exists())

    def test_padding_cannot_crowd_out_players(self):
        from .fast_players import detect
        import torch
        class Fake(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.dummy=torch.nn.Parameter(torch.zeros(1))
            def forward(self,x):
                out=x.new_zeros((len(x),4,135,240))
                out[:,0]=-10
                out[:,0,:,238]=10
                out[:,0,50,85]=4
                return out
        result=detect(Fake(),[np.zeros((540,960,3),np.uint8)])
        self.assertEqual(result,[[[340,218,35,.982]]])

    def test_student_cannot_use_production(self):
        from .pipeline import run_v2_pipeline
        with self.assertRaisesRegex(ValueError,'isolated outputs'):
            run_v2_pipeline('unused','unused',benchmark_student=True)

    def test_ball_adapter(self):
        from .fast_players import ball_boxes
        hit=[[480,270,.97]]
        stream=SimpleNamespace(error=None,rows=[hit]*4)
        ingest=SimpleNamespace(width=1280,height=720,live_frame_mask=[True]*4,cut_frames=[])
        result=ball_boxes(stream,ingest,[1],6)
        self.assertFalse(result[0])
        self.assertEqual(result[2][0].foot_px,(640,360))
        self.assertEqual(result[2][0].source,'camera_ball')
        stream.error='RuntimeError'
        with self.assertRaises(RuntimeError):ball_boxes(stream,ingest,[],6)

    def test_review_merge(self):
        periods=[dict(offset_s=0,duration=15,anchors=[]),dict(offset_s=15,duration=12,anchors=[])]
        original=[dict(id='M1',period=1,s=5,after=1,corrected_s=4.5,state='second ball')]
        change=dict(timestamp_s=5.1,previous_s=4.1,team='AWAY',contacts=[1,3])
        other=dict(change,timestamp_s=20.1,previous_s=18.3)
        out=merge_events(original,[change,other],periods)
        self.assertEqual(len(out),2)
        self.assertEqual(out[0]['state'],'second ball')
        self.assertEqual(out[1]['state'],'pending')
        self.assertEqual(out[1]['period'],2)
        self.assertNotIn('camera',original[0])
        with self.assertRaises(ValueError):
            merge_events(original,[dict(other,previous_s=14.9)],periods)
        with self.assertRaises(ValueError):merge_events([],[change,change],periods)

    def test_teacher_assignment(self):
        data=[[[40,60,30,.97],[46,62,28,.98]]]
        result=agreement(data,[[[42,61,29,.9]]])
        self.assertEqual(result['matched'],1)
        self.assertEqual(result['reference'],2)
        self.assertEqual(agreement(data,[[]])['matched'],0)
        with self.assertRaises(ValueError):agreement(data,[])

    def test_through_ball_without_control(self):
        balls=[[[20+20*i,150,.99]] for i in range(10)]
        bodies=[[[48,150,30,'AWAY'],[152,150,30,'HOME']]]*10
        out=analyze(balls,bodies,[[]]*10,6,[True]*10,[])
        self.assertEqual(out['changes'],[])

    def test_mask_and_cut(self):
        hit=[[50,100,.97]]
        self.assertEqual(select([hit,hit],6,[True,True],[1]),[None,None])
        self.assertEqual(select([hit,hit,hit],6,[True,False,True]),[None,None,None])
        self.assertEqual(select([hit,[],hit],6,[True]*3)[1],None)
        with self.assertRaises(ValueError):select([hit],6,[])

    def test_ambiguity(self):
        pair=[[50,100,.97],[500,100,.97]]
        self.assertEqual(select([pair]*4,6,[True]*4),[None]*4)
        same=[[50,100,.97],[52,100,.97]]
        self.assertTrue(all(select([same]*4,6,[True]*4)))

    def test_duel(self):
        players=[[108,112,30,'HOME'],[109,112,31,'AWAY']]
        self.assertIsNone(controller([[108,60]],players))
        self.assertIsNone(measure([109,112,.98],players,None))
        self.assertIsNone(measure([108,81,.98],players[:1],None))
        self.assertIsNone(measure(None,players,None))

    def test_control_boundaries(self):
        q=[[[30+i*5,150,.99]] for i in range(10)]
        bodies=[[[30+i*5,150,30,'AWAY' if i<5 else 'HOME']] for i in range(10)]
        def run(rows,cuts):
            return analyze(rows,bodies,[[]]*10,6,[True]*10,cuts,offset=130)
        r=run(q,[])
        self.assertEqual(len(r['changes']),1)
        self.assertEqual(r['changes'][0]['team'],'HOME')
        self.assertAlmostEqual(r['changes'][0]['vod_s'],130+5/6,places=3)
        self.assertEqual(run(q,[5])['changes'],[])
        self.assertEqual(run([q[0]]*10,[])['changes'],[])

    def test_badges_alone_never_score(self):
        bodies=[[[50,100,30,'HOME' if i<8 else 'AWAY']] for i in range(16)]
        r=analyze([[]]*16,bodies,[[[50,48]]]*16,6,[True]*16,[])
        self.assertFalse(r['changes'])
        self.assertFalse(r['observations'])

    def test_reader_failure(self):
        s=CameraStream('cpu')
        s.append([], [True])
        self.assertEqual(s.error,'ValueError')
        self.assertEqual(s.rows,[])

    def test_opaque_panel(self):
        f=np.full((540,960,3),(50,145,55),np.uint8)
        self.assertFalse(radar_obscures_feet(f))
        self.assertEqual(extract_turf_mask(f)[452,475],0)
        self.assertEqual(extract_turf_mask(f,for_players=True)[452,475],255)
        f[434:513,385:575]//=2
        self.assertTrue(radar_obscures_feet(f))
        self.assertEqual(extract_turf_mask(f,for_players=True)[452,475],0)
        self.assertIsNone(board_position(f))

    @unittest.skipUnless((LAB/'pilot.json').exists(),'local development fixture')
    def test_real_hud(self):
        ff=dict(frames(1,[105,1401]))
        self.assertIsNotNone(board_position(ff[1401]))
        self.assertFalse(radar_obscures_feet(ff[105]))
        self.assertTrue(radar_obscures_feet(ff[1401]))
        self.assertNotEqual(extract_turf_mask(ff[105],for_players=True)[440,566],0)

    @unittest.skipUnless((LAB/'camera-control.json').exists(),'local development fixture')
    def test_pilot_control(self):
        from .pilot_compare import reviewed_changes
        data=read('camera-control.json')
        comparison=reviewed_changes(read('review.json'),data['changes'])
        self.assertEqual(comparison['matched'],4)
        self.assertEqual(len(data['ball']),5838)
        self.assertTrue(all(x['predicted_s'] is None for x in comparison['moments'] if x['state']!='regain'))
        self.assertTrue(all('winner' not in e and 'loser' not in e for e in data['changes']))

    @unittest.skipUnless((LAB/'ball-checks.json').exists(),'local development fixture')
    def test_excluded_windows(self):
        train=read('ball-centres.json')
        checks=read('ball-checks.json')
        self.assertEqual(train['sha256'],checks['files'][0])
        times=[r['corrected_s'] for r in read('pilot-labels.json')['edits'] if r['id'].startswith('M1')]
        self.assertTrue(all(min(abs(i/6-t) for t in times)>10 for i,x,y in train['points']))

    @unittest.skipUnless((LAB/'ball-checks.json').exists(),'local development fixture')
    def test_real_batch_to_review(self):
        stream=CameraStream('cpu')
        clip=[f for _,f in frames(1,[102,103,104,105])]
        live=[False,True,True,True,True,False]
        stream.append(clip,live)
        self.assertFalse(stream.error)
        self.assertEqual(len(stream.rows),6)
        self.assertFalse(stream.rows[0] or stream.rows[-1])
        ing=SimpleNamespace(width=960,height=540,cut_frames=[0,6],live_frame_mask=live)
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            info=stream.finish(folder,1653934,ing,[[]]*6,[[]]*6,None,6,0)
            self.assertGreaterEqual(info['observations'],3)
            write_report(folder,1653934,['A','B'],[],None,dict(rows=[]),6,0,'',live,info)
            self.assertIn('"camera":{',(folder/'lineup.html').read_text(encoding='utf8'))
            with self.assertRaises(ValueError):
                write_report(folder,222,['A','B'],[],None,dict(rows=[]),6,0,'',live,info)
