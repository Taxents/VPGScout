"""Audit the worker sidecar and legacy report independently."""
from .ball_data import read
from .baseline import LAB,digest,save
from .camera_stream import MODEL,fingerprint
from .pilot_compare import reviewed_changes


def check(student=False,checked=False):
    name='gpu-student' if student else 'gpu-camera'
    if checked:name+='-checked'
    run=read(name+'/match_analysis.json')
    camera=read(name+'/camera-control.json')
    if student:
        from .fast_players import MODEL as WEIGHTS
        if run['coverage']['verified'] or run['coverage']['experimental_player_model']!=digest(WEIGHTS):
            raise ValueError('Experimental model or gate mismatch')
    summary=run['coverage']['camera_control']
    review=read('review.json')
    if not (camera['match_id']==run['source']['match_id']==review['fixture']['match_id']==1653934 and
            [run['home_team'],run['away_team']]==review['clubs'] and
            camera['fps']==run['fps']==6 and len(camera['ball'])==len(camera['contacts'])==len(run['frames'])==5838
            and camera['model']==summary['model'] in (digest(MODEL),fingerprint())):
        raise ValueError('Different source, timebase or model')
    if summary['status']!='review only' or summary['changes']!=len(camera['changes']):
        raise ValueError('Broken camera manifest')
    if any((p or side) and not f['vis'] for p,side,f in zip(camera['ball'],camera['contacts'],run['frames'])):
        raise ValueError('Camera evidence on excluded video')
    if any(c['previous_s']<480<=c['timestamp_s'] for c in camera['changes']):
        raise ValueError('Change bridges halves')
    if any('winner' in c or 'loser' in c for c in camera['changes']):
        raise ValueError('Provisional attribution leak')
    report=dict(summary=summary,legacy=reviewed_changes(review,run['possession']['turnovers']),
        camera=reviewed_changes(review,camera['changes']),published_gate=run['coverage']['verified'],
        lineup=run['coverage'].get('lineup_tracking'),timing=read(name+'.json')['wall_s'])
    if checked:
        from .pass_evidence import audit,PASS_TYPES
        held=read(name+'/pass-proposals.json')
        spells=run['possession']['control_spells']
        if (held['match_id']!=camera['match_id'] or held['run_id']!=run['run_id']
                or held['checks']!=run['coverage']['pass_checks']):
            raise ValueError('Mismatched pass manifest')
        if student and any(s['evidence']=='dfine' for s in spells):
            raise ValueError('Bad ball model attribution')
        camera_checked=run['coverage'].get('pass_camera_check',False)
        retained=[e for e in run['events'] if e['category'] in PASS_TYPES or e['action']=='INTERCEPTION']
        reasons,counts=audit(retained,spells,camera['contacts'] if camera_checked else None,6)
        if any(reasons):raise ValueError('Unsupported pass in tactical input')
        report.update(held=len(held['proposals']),retained=counts,camera_checked=camera_checked)
        print(report['held'],counts,camera_checked)
    prefix='student' if student else 'camera'
    save(LAB/(prefix+('-checked' if checked else '')+'-integrated.json'),report)
    for k in ('legacy','camera'):
        print(k,report[k]['matched'],report[k]['predictions'],[r['predicted_s'] for r in report[k]['moments']])
    print(summary,report['lineup'],report['published_gate'])

if __name__=='__main__':
    import sys
    check('--student' in sys.argv,'--checked' in sys.argv)
