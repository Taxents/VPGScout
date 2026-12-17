"""Development-only camera-control comparison. Side polarity from verified kit mapping."""
import cv2,numpy as np,math
from .ball_data import read
from .baseline import LAB,save
from .camera_control import analyze
from .stage3_tracker import UnsupervisedKitClassifier
from .pilot_compare import reviewed_changes


def evidence(players=None,det=None,icons=None):
    ref=read('pilot.json')
    if det is None:det=read('ball-detections.json')
    meta=det['report']
    if players is None:players=read('camera-players.json')
    if icons is None:icons=read('camera-icons.json')
    timing=read('ball-coverage.json')
    if ref['fixture']['match_id']!=1653934 or ref['kit_order']!=['ACG PCS','DP ESPORT']:
        raise ValueError('This kit mapping is only verified for ACG-DP')
    if any(v['files']!=[s['sha256'] for s in ref['files']] for v in (meta,players,icons,timing)):
        raise ValueError('Mismatched sources')
    if timing['periods']!=[0,2880] or meta['fps']!=6:raise ValueError('Mismatched timebase')
    cv2.setRNGSeed(1973)
    cv2.setNumThreads(1)
    kit=UnsupervisedKitClassifier()
    for row in players['rows']:
        for x,y,h,q,*lab in row:
            kit.observe(np.array(lab,dtype=np.float32),x)
    kit.fit()
    if kit.home_lab[0]<kit.away_lab[0]:kit.flip_teams()
    print('Torso and shorts Lab',kit.home_lab,kit.away_lab)
    bodies=[]
    for row in players['rows']:
        visible=[]
        for x,y,h,q,*lab in row:
            side,confidence=kit.predict(np.array(lab,dtype=np.float32))
            if side in ('HOME','AWAY') and confidence>=.62:
                visible.append([x,y,h,side])
        bodies.append(visible)
    result=analyze(det['periods'][0]+det['periods'][1],bodies,icons['rows'],6,timing['live'],
        sorted(set(timing['cuts']+timing['periods'])))
    result.update(model=meta['model'],files=meta['files'],match_id=meta['match_id'])
    return result,bodies,icons['rows']


def compare():
    result,_,_=evidence()
    review=read('review.json')
    if review['fixture']['match_id']!=result['match_id']:raise ValueError('Different fixture')
    checks=read('ball-checks.json')
    if checks['files']!=result['files']:raise ValueError('Different footage')
    report=reviewed_changes(review,result['changes'])
    report['within_4px']=[]
    for h,points in enumerate(checks['points']):
        n=0
        for i,x,y in points:
            p=result['ball'][h*2880+i]
            n+=int(bool(p) and math.dist(p[:2],[x,y])<=4)
        report['within_4px'].append(n)
    report.update({k:result[k] for k in ('observations','contact_samples','stationary_samples','segments','model')})
    print(report)
    save(LAB/'camera-control.json',result)
    save(LAB/'camera-comparison.json',report)


if __name__=='__main__':compare()
