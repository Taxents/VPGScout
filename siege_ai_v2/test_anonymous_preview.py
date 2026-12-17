import json,tempfile,unittest,zlib
from pathlib import Path
from .anonymous_preview import export,stage
from .radar_world import meters


class Preview(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.file=Path(root.name)/'job'/'match_analysis.json'
        self.file.parent.mkdir()
        def team(i):
            return [[i+4,*meters(40+i,33),0,'','']] if i!=1 else []
        self.world=dict(run_id='job',fps=6,source=dict(url='https://www.twitch.tv/videos/23',match_id=12,offset_s=10),
                        coverage=dict(verified=False,anonymous_pitch=dict(primary_side=1,source='paired_hud',analysis_eligible=False)),
                        frames=[dict(vis=True,cut=False,h=[],a=team(i)) for i in range(3)])
        self.data=dict(match_id=12,vod='23',solo=dict(analysis_eligible=False,layout='triangles',fps=6,start=10,
            match_id=12,frames=[[[[40,33,1,190]],[]],[[],[]],[[[42,33,2,190]],[]]],
            contrast=[dict(end=0,start=2,side=0,src=1,dst=2,points=[[41,33]])]))
        self.write()

    def write(self):
        self.file.write_text(json.dumps(self.world))

    def test_exact_source_and_both_endpoints(self):
        before=self.file.read_bytes()
        self.assertEqual(stage(self.file,self.data),1)
        cache=json.loads(self.file.with_name('playback.json').read_bytes())
        self.assertEqual(cache['source_crc'],zlib.crc32(before))
        side,w=cache['anonymous'][0]
        self.assertEqual((side,w['id'],w['end_id']),(1,4,6))
        self.assertEqual(self.file.read_bytes(),before)
        with self.assertRaises(ValueError):stage(self.file,self.data)

    def test_guards(self):
        for attr,value in [('vis',False),('cut',True)]:
            self.world['frames'][1][attr]=value
            self.write()
            self.assertFalse(export(self.file,self.data)['anonymous'])
            self.world['frames'][1][attr]=not value
        self.world['frames'][0]['a'][0][4]='Someone'
        self.write()
        self.assertFalse(export(self.file,self.data)['anonymous'])
        self.world['coverage']['verified']=True
        self.write()
        with self.assertRaises(ValueError):export(self.file,self.data)

