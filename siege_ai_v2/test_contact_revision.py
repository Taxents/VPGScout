from unittest import TestCase
from copy import deepcopy
from .contact_revision import action_links,basis,project


class ContactRevision(TestCase):
    def setUp(self):
        self.log=dict(match_id=1,control_key='control',track_key='track',fps=6,samples=40,start_s=3,
            changes=[dict(event=0,interval=[6,10],team='HOME',previous_team='AWAY')],
            players=[dict(uid=i,team='HOME' if i<3 else 'AWAY',name=str(i),events=events)
                     for i,events in [(1,[3,4]),(2,[]),(3,[5])]],
            event_index={3:[4,'CARRY'],4:[5,'POSSESSION_WON'],5:[5,'POSSESSION_LOST']},
            contact_links={4:0,5:0})
        self.row=dict(revision=1,event=0,decision='gain',collector=2,previous=3,challenger=1,reason='test case')
        self.doc=dict(schema=1,key=basis(self.log)['key'],history=[self.row])

    def test_replace_replay_and_revert(self):
        original=deepcopy(self.log)
        out=project(self.log,self.doc)
        self.assertEqual(out,project(self.log,self.doc))
        self.assertFalse(out['action_eligible'])
        a,b,c=out['players']
        self.assertEqual(a['model_events'],[3])
        self.assertEqual(a['reviewed'],[[10,'challenger',0]])
        self.assertEqual(b['reviewed'],[[10,'collector',0]])
        self.assertEqual(c['reviewed'],[[6,'previous',0]])
        self.assertEqual(c['model_events'],[])
        self.doc['history'].append(dict(self.row,revision=2,collector=1,challenger=None))
        new=project(self.log,self.doc)
        self.assertEqual(new['players'][1]['reviewed'],[])
        self.assertEqual(new['totals'],{'gain':1})
        for i,k in enumerate(('unclear','restore'),3):
            self.doc['history'].append(dict(self.row,revision=i,decision=k,collector=None,previous=None,challenger=None))
            r=project(self.log,self.doc)
            self.assertFalse(any(p['reviewed'] for p in r['players']))
            self.assertEqual(r['players'][0]['model_events'],[3] if k=='unclear' else [3,4])
        self.assertEqual(original,self.log)

    def test_guards(self):
        for patch in (dict(collector=3),dict(previous=2),dict(challenger=3),dict(decision='retained'),
                      dict(reason=' '),dict(revision=2),dict(event=1),dict(collector=True)):
            with self.assertRaises(ValueError):project(self.log,dict(self.doc,history=[dict(self.row,**patch)]))
        for key in ('control_key','track_key','match_id'):
            with self.assertRaises(ValueError):project(dict(self.log,**{key:'new'}),self.doc)
        self.log['players'].append(self.log['players'][0])
        self.doc['key']=basis(self.log)['key']
        with self.assertRaises(ValueError):project(self.log,self.doc)

    def test_no_guessing_from_nearby_times(self):
        e=dict(event=0,team='HOME',previous_team='AWAY',vod_s=5)
        l=dict(events=[e],control_key='control')
        row=dict(control_event=0,team='HOME',action='POSSESSION_WON',event_id=4,vod_s=5,control_key='control')
        self.assertEqual(action_links(l,[row]),{4:0})
        for patch in (dict(control_event=2),dict(vod_s=5.1),dict(team='AWAY'),dict(control_key='changed')):
            with self.assertRaises(ValueError):action_links(l,[dict(row,**patch)])
        with self.assertRaises(ValueError):action_links(l,[row,dict(row,event_id=5)])


    def test_import_uses_source_roster_and_history(self):
        from .contact_revision import import_review
        self.log['status']='review only'
        doc=dict(match_id=1,schema=1,control_key='control',revisions=self.doc,
                 confirmed={'collector':3,'totals':{'gain':500}})
        r=import_review(self.log,doc)
        self.assertEqual(r['teams']['HOME']['gained'],[0])
        self.assertEqual(r['teams']['AWAY']['lost'],[0])
        self.assertEqual(r['players'][1]['counts']['collector'],1)
        self.assertEqual(r['players'][2]['counts']['collector'],0)
        self.log['players'][0]['name']='Changed'
        with self.assertRaises(ValueError):import_review(self.log,doc)

    def test_camera_only_has_no_implicit_tracking(self):
        from .contact_revision import camera_log
        ledger=dict(match_id=3,control_key='abc',track_key=None,fps=6,start=2,samples={'unknown':80},
                    events=[dict(first=1,last=4,team='HOME',previous_team='AWAY',event=0)])
        raw=camera_log(ledger,[dict(uid=1,name='x',side=0),dict(uid=2,name='y',side=1)])
        doc=dict(schema=1,key=basis(raw)['key'],history=[dict(self.row,collector=1,previous=2,challenger=None)])
        report=project(raw,doc)
        self.assertEqual(report['players'][0]['reviewed'],[[4,'collector',0]])
        self.assertEqual(report['players'][1]['reviewed'],[[1,'previous',0]])
        self.assertIsNone(raw['track_key'])
        with self.assertRaises(ValueError):camera_log(dict(ledger,track_key='new'),[])

