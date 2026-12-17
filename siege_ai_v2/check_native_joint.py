"""Generate candidate cache additions from each archive's own named tracks."""
from .check_interleaved import inputs,LAB,APP,paired_playback,export,build,save,json
from .check_star_identity import page
from .baseline import digest


def run():
    data,d,raw,tmp=inputs()
    name='auto_1658021_atlantico_cf_vs_siege_at_4970'
    saved=APP/'dist/runs'/name
    job=LAB/'joint-worker'/name
    assert digest(saved/'camera-control.json')==digest(job/'camera-control.json')
    data['motion']=build(data,d)
    layer=paired_playback(data,d['live'],raw,d,interleaved=tmp)
    assert layer['joint_windows']>0
    worker=page(job/'lineup.html')
    for k in ('fills','replacements','ball_conflicts'):worker['motion'][k]={int(i):p for i,p in worker['motion'][k].items()}
    for tag,folder,report,file in [
        ('worker',job,worker,job/'playback.json'),
        ('saved',saved,data,APP/'dist/playback-cache'/(name+'.json'))]:
        current=json.loads(file.read_text())
        result=export(folder/'match_analysis.json',report,report['motion'])
        assert result['source_crc']==current['source_crc'] and result['run']==current['run']==name
        assert result['cuts']==current['cuts'] and result['count']==current['count']
        if tag=='worker':assert json.loads(json.dumps({k:v for k,v in result.items() if k!='joint'}))==current
        # Preserve the existing playback decisions. Only the optional new field is added.
        current['joint']=result['joint']
        assert any(p['start']==2967 for p in current['joint'])
        print(tag,len(result['joint']),len(current['spans']),result['source_crc'])
        save(LAB/('native-joint-'+tag+'-cache.json'),current)


if __name__=='__main__':run()
