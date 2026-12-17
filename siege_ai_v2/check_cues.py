"""Validate the bounded HUD reader on captured match evidence. Does not fetch media."""
from .ball_data import read
from .possession_cues import windows


def validate(summary,folder):
    d=read(folder+'/camera-control.json')
    if (summary['match_id']!=d['match_id'] or d['cue_version']!=1
            or summary['camera']['model']!=d['model'] or summary['frames']!=len(d['live'])):
        raise ValueError('Camera evidence mismatch')
    indices=set(windows(d))
    seen=set()
    stats=summary['camera']['cues']
    if (len(indices)!=stats['windows'] or stats['scanned']>len(indices)
            or len(d['active_tags'])!=stats['tags'] or stats['tags']>stats['scanned']):
        raise ValueError('Window timing mismatch')
    for i,side,x,y,h,u,v,w in d['active_tags']:
        if (i not in indices or i in seen or side not in ('HOME','AWAY') or h<14
                or not 11<=y-h-v<=34 or abs(x-u)>max(9,.29*h)):
            raise ValueError('Unbound active indicator')
        seen.add(i)
    print(summary['match_id'],stats)
    return stats


def check():
    s=read('cues-screen.json')
    if not validate(s,s['folder'])['tags']:raise ValueError('No caption evidence')
    if validate(read('gpu-sequence.json'),'gpu-sequence')['scanned']:
        raise ValueError('Redundant caption pass with controller icons')


if __name__=='__main__':check()

