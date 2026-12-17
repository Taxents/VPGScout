"""Read-only inventory and recoverable pre-migration snapshot."""
from pathlib import Path
import hashlib, importlib.metadata as md, json, sqlite3, sys, zipfile, shutil
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT/'siege-studio'
DB = APP/'dist/data/vpg_intelligence.sqlite'
LAB = APP/'validation'
ELIGIBLE = """SELECT f.*,count(p.match_id) n,
count(DISTINCT CASE WHEN p.vpg_user_id>0 THEN p.vpg_user_id END) ids,
sum(p.team_name=f.home_team) h,sum(p.team_name=f.away_team) a
FROM fixtures f JOIN leagues l USING(league_slug) LEFT JOIN player_matches p USING(match_id)
WHERE f.status='complete' AND f.season=l.season AND l.sync_mode='full_vod'
AND f.home_score IS NOT NULL AND f.away_score IS NOT NULL AND f.is_forfeit=0
AND julianday(f.kickoff_utc)<=julianday('now') GROUP BY f.match_id"""

def now():
    return datetime.now(timezone.utc).isoformat()

def read(db=DB):
    c=sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True)
    c.execute('PRAGMA query_only=ON')
    c.row_factory=sqlite3.Row
    return c

def audit(c):
    rows=c.execute(f"""SELECT league_slug, count(*) eligible,sum(n=0) missing,
        sum(n=22 and ids=22 and h=11 and a=11) strict,
        sum(n=22 and ids=22 and h=11 and a=11 and data_synced=0) stale_false,
        sum(data_synced=1 and not (n=22 and ids=22 and h=11 and a=11)) stale_true
        FROM ({ELIGIBLE}) GROUP BY league_slug ORDER BY league_slug""")
    leagues=[dict(r) for r in rows]
    return dict(utc=now(),leagues=leagues,totals={k:sum(r[k] or 0 for r in leagues)
                 for k in ['eligible','missing','strict','stale_false','stale_true']},
                 queue=dict(c.execute('select status,count(*) from vod_processing_queue group by status')))

def digest(path):
    with open(path,'rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def save(path,obj):
    tmp=path.with_suffix('.partial')
    tmp.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf8')
    tmp.replace(path)

def freeze(folder):
    folder.mkdir(parents=True,exist_ok=False)
    snap=folder/'studio.sqlite'
    src=read()
    with sqlite3.connect(snap) as dst:
        src.backup(dst)
    dst.close()
    src.close()
    copied=folder/'restore-check.sqlite'
    shutil.copyfile(snap,copied)
    c=read(copied)
    assert c.execute('pragma integrity_check').fetchone()[0]=='ok'
    inventory=audit(c)
    c.close()
    assert digest(snap)==digest(copied)
    copied.unlink()
    files=[snap,APP/'dist/siege-studio.exe',APP/'Cargo.toml',APP/'Cargo.lock',APP/'build.rs',
           APP/'build_msvc.cmd',APP/'REVIEW.md',APP/'TECHNICAL_PLAN.md']
    for d in ['src','ui','assets','dist/models','models']:
        files.extend(p for p in (APP/d).rglob('*') if p.is_file())
    files.extend((APP/'dist').glob('*.dll'))
    files.extend((ROOT/'siege_ai_v2').glob('*.sql'))
    for package in ['fc27_cv_analytics','siege_ai_v2']:
        files.extend((ROOT/package).rglob('*.py'))
        files.extend(p for p in (ROOT/package/'models').rglob('*') if p.is_file())
    files.extend((ROOT/'fc27_cv_analytics/weights').glob('*.pt'))
    hub=Path.home()/'.cache/huggingface/hub'
    mapping={str(p.relative_to(ROOT).as_posix()):p for p in files}
    for model in ['facebook--dinov2-small','ustc-community--dfine-large-obj2coco-e25']:
        base=hub/('models--'+model)
        for p in (base/'snapshots').rglob('*'):
            if p.is_file():
                mapping['hf/'+p.relative_to(hub).as_posix()]=p
    hashes={k:digest(p) for k,p in mapping.items()}
    archive=folder/'runtime.zip'
    with zipfile.ZipFile(archive,'x',allowZip64=True) as z:
        for k,p in mapping.items():
            z.write(p,k)
    with zipfile.ZipFile(archive) as z:
        for k,h in hashes.items():
            with z.open(k) as f:
                assert hashlib.file_digest(f,'sha256').hexdigest()==h,k
    versions={p.metadata['Name']:p.version for p in md.distributions() if p.metadata['Name']}
    save(folder/'snapshot.json',dict(utc=now(),hashes=hashes,archive_sha256=digest(archive),
                                  packages=versions,python=sys.version,inventory=inventory))
    print(len(mapping),archive.stat().st_size,inventory['totals'])

if __name__=='__main__':
    if sys.argv[1:]==['freeze']:
        freeze(APP/'backups'/datetime.now().strftime('baseline-%Y%m%d-%H%M%S'))
    else:
        print(json.dumps(audit(read()),indent=2))
