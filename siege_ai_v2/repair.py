"""Replay a frozen sample against a copy, then optionally apply checked revisions."""
from .baseline import DB,LAB,read,save,audit,now
from .lineups import check_existing,hydrate
import json,sqlite3,sys

def apply(path):
    c=sqlite3.connect(path,timeout=10)
    c.row_factory=sqlite3.Row
    before=audit(c)
    with c:
        check_existing(c)
    for f in sorted((LAB/'sample').glob('*.json')):
        data=json.loads(f.read_text(encoding="utf8"))
        hydrate(c,int(f.stem),lambda p:data["players"] if p.endswith('/data/') else data['meta'])
    after=audit(c)
    states=dict(c.execute("select state,count(*) from lineup_health group by state"))
    assert c.execute("PRAGMA quick_check").fetchone()[0]=='ok'
    c.close()
    return dict(before=before,after=after,states=states)

if __name__=="__main__":
    path=LAB/'reconciliation.sqlite'
    if path.exists():raise FileExistsError('Retain or rename existing reconciliation snapshot first')
    src=read()
    dst=sqlite3.connect(path)
    src.backup(dst)
    dst.close()
    src.close()
    pilot=apply(path)
    repeated=apply(path)
    assert pilot['after']['totals']==repeated['after']['totals']
    assert pilot['after']['totals']['strict']>=pilot['before']['totals']['strict']
    assert pilot['before']['totals']['eligible']==pilot['after']['totals']['eligible']
    save(LAB/'repair-preview.json',pilot)
    print(pilot['after']['totals'],pilot['states'])
    if sys.argv[1:]==['--apply']:
        if len(list((LAB/'sample').glob('*.json')))!=100:raise ValueError('incomplete sample')
        actual=apply(DB)
        save(LAB/'repair-result.json',actual)
        print(actual['after']['totals'],actual['states'])
