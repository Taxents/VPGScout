"""Read back two separately processed runs of the same public fixture."""
from .baseline import LAB,save,digest
from .check_star_identity import page
from .check_trajectory import measure
from collections import Counter
import json


def audit():
    results={}
    for name in ('ball-motion-worker','witness-worker'):
        folder=next((LAB/name).glob('auto_1658021_*'))
        data=page(folder/'lineup.html')
        d=json.loads((folder/'camera-control.json').read_bytes())
        m=data['motion']
        stats=measure(data,d,m)
        cache=json.loads((folder/'playback.json').read_bytes())
        hashes={f:digest(folder/f) for f in ('lineup-players.json','lineup-control.json','camera-control.json')}
        results[name]=dict(total=sum(map(Counter,stats.values()),Counter()),RCB=stats['RCB'],
            linked=sum('end_id' in s for s in cache['spans']),hashes=hashes,track=data['track_key'])
        print(name,results[name]['total'],results[name]['RCB'],results[name]['linked'])
    old,new=results.values()
    print('Same track',old['track']==new['track'],'same hashes',old['hashes']==new['hashes'])
    save(LAB/'witness-worker-comparison.json',results)


if __name__=='__main__':audit()
