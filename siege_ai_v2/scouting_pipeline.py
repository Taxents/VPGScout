"""Run a registered replay through measurement, identification, reports and blind review."""
import argparse
from contextlib import closing,contextmanager
from hashlib import sha256
import json
import shutil
from pathlib import Path
import sqlite3
import time

from .scouting_audit import DB,TRIALS,reader
from .scouting_refresh import refresh,digest
from .scouting_report_cache import Contexts,active_sources,visual_key
from .scouting_contacts import measurement_files,measurement_folder
from .scouting_blind import build,NoWindows
from .scout_evidence import roster


def inspect_source(source,database):
    m=json.loads((source/"manifest.json").read_bytes())
    if digest(source/"timeline.json")!=m["revision"]:
        raise ValueError("tracking checksum mismatch")
    d=json.loads((source/"timeline.json").read_bytes())
    if (type(d["id"])!=int or d["id"]<=0 or m["fixture"]!=d["id"] or d["fps"]!=6
            or m["frames"]!=len(d["frames"]) or not d.get("persistent_slots")
            or type(d["start"]) not in (int,float) or not 0<=d["start"]<864000
            or not str(d["vod"]).isascii() or not str(d["vod"]).isdigit()
            or d["analysis_eligible"]!=m["analysis_eligible"]):
        raise ValueError("invalid registered replay")
    if any(v is not None and (not str(v).isascii() or not str(v).isdigit())
           for v in (d.get("peer_vod"),)):
        raise ValueError("invalid secondary source")
    with closing(reader(database)) as c:
        people=roster(c,d["id"])
        f=c.execute("""SELECT home_team,away_team FROM fixtures WHERE match_id=?
                       AND status='complete' AND is_forfeit=0""",(d["id"],)).fetchone()
        if (not f or len(people)!=22 or f[0]==f[1]
                or any(sum(p["club"]==side for p in people)!=11 for side in f)):
            raise ValueError("unverified fixture lineup")
    return d,m["revision"]


def cached_names(source,d,rev):
    from .scouting_links import observation_root
    from .scouting_name_scan import reader_version
    folder=observation_root(source,rev)
    version=reader_version() if "scouting_provenance" in d else None
    fingerprints=set()
    for t in range(0,len(d["frames"]),180):
        try:
            item=json.loads((folder/f"{t:06d}.json").read_bytes())
            spec=item["spec"]
            if version and spec.get("version")!=version:
                return False
            if (spec["revision"]!=rev or spec["fixture"]!=d["id"] or spec["first"]!=t
                    or spec["end"]!=min(t+180,len(d["frames"])) or not isinstance(item["hits"],list)):
                return False
            fingerprints.add(spec["reader"])
        except (FileNotFoundError,ValueError,TypeError,KeyError):
            return False
    return len(fingerprints)==1


def reuse_observations(data,source,d,rev):
    """Rebind raw OCR and marker measurements only. Always recompute assignments."""
    if source.parent.parent.resolve()!=(data/"scouting-intake").resolve():
        return 0
    pointer=data/"scouting-evidence"/str(d["id"])/"refresh.json"
    if not pointer.exists():
        return 0
    old=json.loads(pointer.read_bytes())["revision"]
    if old==rev or len(old)!=64 or any(c not in "0123456789abcdef" for c in old):
        return 0
    prior=source.parent/old
    if not (prior/"timeline.json").is_file() or digest(prior/"timeline.json")!=old:
        return 0
    other=json.loads((prior/"timeline.json").read_bytes())
    if (any(d[k]!=other[k] for k in ("id","vod","start","fps","source_screen")) or
        any(d["scouting_provenance"][k]!=other["scouting_provenance"][k] for k in ("camera_blocks","capture"))
        or [f["live"] for f in d["frames"]]!=[f["live"] for f in other["frames"]]
        or not cached_names(prior,other,old)):
        return 0
    count=0
    for folder in ("scouting-observations","scouting-controllers"):
        root=source.parent.parent/folder
        if (root/rev).exists():
            continue
        from .scouting_links import blocks
        paths=blocks(prior,old) if folder=="scouting-observations" else list((root/old).glob("*.json"))
        readers=("scouting_nameplates.py","scouting_name_scan.py") if folder=="scouting-observations" else (
            "overhead.py","scouting_controller_scan.py")
        if not paths or min(p.stat().st_mtime_ns for p in paths)<max(
                Path(__file__).with_name(k).stat().st_mtime_ns for k in readers):
            continue
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(dir=root) as tmp:
            stage=Path(tmp)/"derived"
            stage.mkdir()
            for path in paths:
                item=json.loads(path.read_bytes())
                if item["spec"]["revision"]!=old:
                    raise ValueError("unbound source block")
                item["spec"]["revision"]=rev
                item["derived_from"]=dict(revision=old,checksum=digest(path))
                (stage/path.name).write_text(json.dumps(item,separators=(",",":")),encoding="utf8")
            stage.rename(root/rev)
            count+=len(paths)
    return count


def registered_copy(source,data,revision):
    """Keep local imports and all derived caches under the app data directory."""
    if source.resolve().parent==TRIALS.resolve():
        return source
    if (source.resolve().parent.parent==(data/"scouting-reconstructions").resolve()
            and source.name==revision and source.parent.name.isdigit()
            and (source.parent/"measurements"/"source.json").is_file()):
        return source
    if (source.resolve().parent.parent==(data/"scouting-intake").resolve()
            and source.name==revision and (source.parent/"source.json").is_file()):
        return source
    root=data/"scouting-imports"/"revisions"/revision
    root.mkdir(exist_ok=True,parents=True)
    paths=[Path("manifest.json"),Path("timeline.json")]
    camera=source/"measurements"
    if camera.is_dir():
        paths.extend(Path("measurements")/p.name for p in camera.iterdir()
                     if p.name=="source.json" or
                     (p.name.endswith(".json.gz") and p.name[:-8].isdigit() and len(p.name)==14))
    for path in paths:
        original=source/path
        dest=root/path
        if dest.exists():
            if digest(dest)!=digest(original):
                raise ValueError("import differs from registered content")
            continue
        dest.parent.mkdir(exist_ok=True,parents=True)
        tmp=dest.with_name(dest.name+".partial")
        shutil.copyfile(original,tmp)
        if digest(tmp)!=digest(original):
            raise ValueError("source changed during import")
        tmp.replace(dest)
    if digest(root/"timeline.json")!=revision:
        raise ValueError("invalid imported timeline")
    return root


@contextmanager
def attempt(c,data,revision,stage,*,modern=False):
    """Keep attempts separate from the current status of each stage."""
    start=time.monotonic()
    initial=shutil.disk_usage(data).free
    records="studio_analysis_attempts" if modern else "attempts"
    seq=c.execute(f"""INSERT INTO {records}(revision,stage,started,status,free_before)
        VALUES(?,?,datetime('now'),'running',?)""",(revision,stage,initial)).lastrowid
    status="complete"
    reason=None
    try:
        yield
    except InterruptedError:
        status,reason="paused","game guard"
        raise
    except NoWindows:
        status,reason="withheld","no qualifying movement"
        raise
    except Exception as exc:
        status,reason="failed",type(exc).__name__
        raise
    finally:
        c.execute(f"""UPDATE {records} SET status=?,reason=?,elapsed=?,free_after=? WHERE id=?""",
            (status,reason,round(time.monotonic()-start,3),shutil.disk_usage(data).free,seq))


def recover(c,*,modern=False):
    if modern:
        for table in ("studio_analysis_attempts","studio_analysis_stages"):
            c.execute(f"UPDATE {table} SET status='interrupted',reason='lost worker' WHERE status='running'")
        return
    c.execute("""CREATE TABLE IF NOT EXISTS attempts(
        id INTEGER PRIMARY KEY,revision TEXT,stage TEXT,started TEXT,status TEXT,
        free_before INTEGER,free_after INTEGER,elapsed REAL,reason TEXT)""")
    # Called only by the holder of the worker lease.
    for table in ("attempts","stages"):
        c.execute(f"UPDATE {table} SET status='interrupted',reason='lost worker' WHERE status='running'")


def pipeline(database,sources,guard,offline=False,expected_revision=None):
    if expected_revision is not None and len(sources)!=1:
        raise ValueError("pinned import requires one source")
    data=database.parent
    from siege_engine.store import enabled
    modern=enabled(database)
    journal=database if modern else data/"scouting-jobs.sqlite"
    with closing(sqlite3.connect(journal,timeout=10 if modern else 0,isolation_level=None)) as c:
        if not modern:c.execute("""CREATE TABLE IF NOT EXISTS stages(
            revision TEXT, stage TEXT, status TEXT, elapsed REAL, updated TEXT, reason TEXT,
            PRIMARY KEY(revision,stage))""")
        # A separate lock connection keeps each checkpoint durable after interruption.
        with closing(sqlite3.connect(data/"scouting-jobs.lock",timeout=0)) as lease,closing(Contexts(database)) as contexts:
            lease.execute("BEGIN EXCLUSIVE")
            recover(c,modern=modern)
            seen=set()
            ready=[]
            for source in sources:
                guard()
                d,rev=inspect_source(source,database)
                if expected_revision is not None and rev!=expected_revision:
                    raise ValueError("replay changed since it was queued")
                if d["id"] in seen:
                    raise ValueError("duplicate fixture")
                seen.add(d["id"])
                ready.append((registered_copy(source,data,rev),d["id"],rev))
                del d
            if not ready:
                raise ValueError("no tracking revisions")
            for source,fixture,rev in ready:
                d,confirmed=inspect_source(source,database)
                if d["id"]!=fixture or confirmed!=rev:raise ValueError("registered source changed")
                combined=False
                def checkpoint(stage,status,start,reason=None):
                    target=("studio_analysis_stages(job,stage,status,elapsed,updated,reason)" if modern else "stages")
                    c.execute(f"INSERT OR REPLACE INTO {target} VALUES(?,?,?,?,datetime('now'),?)",
                              (rev,stage,status,round(time.monotonic()-start,3),reason))
                    print(d["id"],stage,status,flush=True)
                for stage in ("measurements","names","controllers","report"):
                    start=time.monotonic()
                    checkpoint(stage,"running",start)
                    with attempt(c,data,rev,stage,modern=modern),stage_state(checkpoint,stage,start):
                        guard()
                        if stage=="measurements":
                            files=measurement_files(source,d)
                            if not files or not all(p.is_file() for p in files):
                                if offline:
                                    raise FileNotFoundError("missing camera measurements")
                                from .scouting_capture import capture
                                capture(d,measurement_folder(source))
                                files=measurement_files(source,d)
                                if not files or not all(p.is_file() for p in files):
                                    raise ValueError("incomplete measurements")
                        elif stage=="names":
                            if d.get("scouting_provenance",{}).get("signals"):
                                if offline:
                                    visual_key(database,d,[digest(p) for p in measurement_files(source,d)])
                                    combined=True
                                    continue
                                from .recovery_signals import load as signals
                                validated=signals(database,d,source=source)
                                if not validated or validated["checksum"]!=d["scouting_provenance"]["signals"]:
                                    raise ValueError("missing bound recognition signals")
                                if not offline:
                                    from .scouting_caption_store import collect as captions
                                    from .scouting_small_text import collect as small_text
                                    labels=captions(database,source,d,validated)
                                    small_text(database,source,d,validated,labels)
                                combined=True
                                del validated
                                continue
                            reused=reuse_observations(data,source,d,rev)
                            if reused:
                                print(d["id"],"reused observation blocks",reused,flush=True)
                            if not cached_names(source,d,rev):
                                if offline:
                                    raise FileNotFoundError("missing nameplate blocks")
                                from .scouting_name_scan import run
                                run(source,database,combined=True)
                        elif stage=="controllers":
                            if combined:continue
                            from .scouting_controller_scan import scan
                            scan(source,offline=offline)
                        else:
                            if digest(source/"timeline.json")!=rev:
                                raise ValueError("tracking revision changed")
                            def paused():
                                try:guard()
                                except InterruptedError:return True
                                return False
                            result=refresh(database,[source],paused,contexts=contexts)[0]
                            if result["status"]=="paused":raise InterruptedError("game guard")
                            if result["status"] not in ("built","cached"):
                                raise ValueError(result.get("reason","report failed"))
                            print(fixture,"report",result["status"],result.get("seconds",""),flush=True)
            batch=sha256("".join(sorted(r for _,_,r in ready)).encode()).hexdigest()
            with attempt(c,data,batch,"dossiers"):
                guard()
                from .scouting_dossiers import build as dossiers
                print("Recruitment",dossiers(database),flush=True)
            with attempt(c,data,batch,"control sample"):
                guard()
                from .scouting_validation import make
                validation=data/"scouting-validation"
                package,windows,skipped=make(data/"scouting-evidence",seen,validation,guard)
                print("Independent control review",package.name,windows,skipped,flush=True)
                if windows:
                    temp=validation/"latest.partial"
                    temp.write_text(package.name,encoding="ascii")
                    temp.replace(validation/"latest.txt")
            with attempt(c,data,batch,"assessment"):
                guard()
                blind=data/"scouting-blind"
                folder,counts=build(data/"scouting-evidence",blind,fixtures=seen)
                temp=blind/"active.partial"
                temp.write_text(folder.name,encoding="ascii")
                temp.replace(blind/"active.txt")
            print("Blind review",folder.name,dict(counts))
            return folder


@contextmanager
def stage_state(checkpoint,stage,start):
    try:
        yield
    except InterruptedError:
        checkpoint(stage,"paused",start,"game guard")
        raise
    except Exception as exc:
        checkpoint(stage,"failed",start,type(exc).__name__)
        raise
    else:
        checkpoint(stage,"complete",start)


if __name__=="__main__":
    from .scouting_name_scan import guard
    parser=argparse.ArgumentParser()
    parser.add_argument("sources",nargs="*",type=Path)
    parser.add_argument("--db",type=Path,default=DB)
    parser.add_argument("--offline",action="store_true")
    parser.add_argument("--expected-revision")
    args=parser.parse_args()
    try:
        pipeline(args.db,args.sources or active_sources(args.db),guard,args.offline,args.expected_revision)
    except InterruptedError:
        raise SystemExit(75)
    except NoWindows:
        raise SystemExit(3)
