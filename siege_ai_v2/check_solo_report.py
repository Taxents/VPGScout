"""Exercise write_report using the real archived camera timeline with the new single-feed crop evidence."""
import json,numpy as np
from .baseline import LAB,save
from .lineup_report import write_report
from .check_solo_paths import fixture


def run():
    folder=next((LAB/'opposing-integrated').glob('auto_1664581*'))
    d=json.loads((folder/'camera-control.json').read_bytes())
    original=json.JSONDecoder().raw_decode((folder/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
    store=np.load(LAB/'solo-stream.npz')
    raw=np.load(LAB/'solo-2953157619-1480.npz')
    assert all(np.array_equal(raw[k],store[k]) for k in ('points','offsets','start','hz','vod'))
    assert store['vod']==original['vod'] and store['start']==d['offset'] and store['hz']==d['fps']
    rows=np.split(store['points'],store['offsets'][1:-1])
    # The full job reads one frame past the 1014s integer probe. Leave that sample empty.
    assert len(rows)+1==len(d['live'])
    rows.append(np.empty((0,13),np.uint8))
    output=LAB/'solo-review'
    output.mkdir(exist_ok=True)
    save(output/'camera-control.json',d)
    summary=write_report(output,d['match_id'],original['clubs'],[],None,
        dict(rows=[],anonymous_shapes=rows),6,1480,'https://www.twitch.tv/videos/'+original['vod'],
        d['live'],original['camera'],d['cuts'])
    print(summary.get('anonymous_radar'))
    page=json.JSONDecoder().raw_decode((output/'lineup.html').read_text(encoding='utf8').split('const data=')[1])[0]
    assert page['control']==original['control'] and not page['solo']['analysis_eligible']
    assert page['tracking'] is None and not page['solo']['frames'][-1][0]
    save(LAB/'solo-report.json',summary)


if __name__=='__main__':run()
