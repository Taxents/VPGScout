from .check_interleaved import inputs,LAB,APP,paired_playback,export,build,deepcopy,measure,Counter,save,write_view,json
from .interleaved_radar import refine


def run():
    data,d,raw,temp=inputs()
    src=APP/'dist/runs/auto_1658021_atlantico_cf_vs_siege_at_4970/match_analysis.json'
    tr=data['tracking']
    blocked={(i,p['symbol']) for p in data['disputed_tracks'] for i in range(p['first'],p['last']+1)}
    ledger=json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    data['motion']=build(data,d)
    base=paired_playback(data,d['live'],raw,d)
    results={}
    for lag in (None,-18,18,0):
        m=deepcopy(base)
        if lag is not None:refine(tr,m,raw,temp[lag:]+temp[:lag],d['live'],blocked)
        summary=measure(data,d,m)
        cache=export(src,data,m)
        result=dict(total=sum(map(Counter,summary.values()),Counter()),roles=summary,
                    changed=len(m.get('replacements',{})),windows=m.get('second_reader_windows',0),
                    links=m.get('witness_links',0),native=len(cache['spans']))
        if lag is not None:
            result['reasons']=Counter(g['reason'] for g in m['unresolved'])
            assert len(m['unresolved'])==result['total']['interruptions']
            assert all(sum(g['symbol']==s['symbol'] for g in m['unresolved'])==summary[s['role']]['interruptions'] for s in tr['slots'])
        print(lag,result['total'],summary['RCB'],result['changed'],result['windows'],result['links'],result['native'],flush=True)
        if lag:assert not result['changed'] and not result['windows'] and not result['links']
        results[str(lag)]=result
    data['motion']=m
    assert ledger==json.dumps([tr,data['control'],data['player_log']],sort_keys=True)
    write_view(data,LAB/'interleaved-review.html')
    save(LAB/'interleaved-controls.json',results)


if __name__=='__main__':run()
