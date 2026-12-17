"""Translate checked HUD fragment links to native playback without rewriting measurements."""
import json,zlib
from .radar_world import meters


def export(source,data):
    raw=source.read_bytes()
    world=json.loads(raw)
    coverage=world['coverage']
    info=coverage.get('anonymous_pitch') or {}
    s=data['solo']
    frames=world['frames']
    side=info.get('primary_side')
    if (coverage.get('verified') is not False or info.get('source')!='paired_hud'
            or info.get('analysis_eligible') is not False or s.get('analysis_eligible') is not False
            or s.get('layout')!='triangles' or side not in (0,1)
            or s['match_id']!=data['match_id'] or world['run_id']!=source.parent.name
            or world['fps']!=s['fps'] or s['fps']!=6 or len(frames)!=len(s['frames'])
            or world['source']!=dict(url='https://www.twitch.tv/videos/'+data['vod'],
                                     match_id=s['match_id'],offset_s=s['start'])):
        raise ValueError('Different anonymous source')
    def endpoint(i,k,key):
        marks=[p for p in s['frames'][i][k] if p[2]==key and p[3]>=145]
        if len(marks)!=1:return
        x,y=meters(*marks[0][:2])
        team='ha'[side^k]
        match=[p for p in frames[i][team] if not p[3] and not p[4]
               and abs(p[1]-x)<.006 and abs(p[2]-y)<.006]
        if len(match)==1:return match[0]
    links=[]
    for w in s.get('contrast',()):
        i,j,k=w['end'],w['start'],w['side']
        if not (0<=i<j<len(frames) and 1<=j-i-1==len(w['points'])<=9 and k in (0,1)):continue
        if any(not frames[t]['vis'] or (t>i and frames[t]['cut']) for t in range(i,j+1)):continue
        a,b=endpoint(i,k,w['src']),endpoint(j,k,w['dst'])
        if not a or not b or a[0]==b[0]:continue
        pts=[a[1:3],*[meters(x,y) for x,y in w['points']],b[1:3]]
        links.append([side^k,dict(id=a[0],end_id=b[0],start=i,points=pts,replaced=[])])
    return dict(schema=1,run=world['run_id'],source_crc=zlib.crc32(raw),count=len(frames),
                side=side,cuts=[],spans=[],anonymous=links)


def stage(source,data):
    layer=export(source,data)
    if not layer['anonymous']:return
    dest=source.with_name('playback.json')
    if dest.exists():raise ValueError('Existing playback layer')
    temp=dest.with_suffix('.partial')
    temp.write_text(json.dumps(layer,allow_nan=False,separators=(',',':')),encoding='utf8')
    temp.replace(dest)
    return len(layer['anonymous'])

