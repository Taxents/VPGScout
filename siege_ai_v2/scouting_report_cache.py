"""Bound inputs to a display report, kept separate from approved statistics."""
from hashlib import sha256
import json
from pathlib import Path
import re

from .scouting_audit import reader,TRIALS


def hash_file(path):
    with path.open("rb") as stream:
        return sha256(stream.read()).hexdigest()


def key(value):
    return sha256(json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(",",":"),
                              allow_nan=False).encode()).hexdigest()


def selected(base):
    value=(base/"active.txt").read_text(encoding="ascii")
    if not re.fullmatch("[a-f0-9]{64}",value):raise ValueError("invalid active source")
    return value


def reported_revision(database,mid):
    """Resolve alternate feeds by the complete, published local report.

    An abandoned import, an unverified preview or a newer folder timestamp
    cannot determine which match should be used for a refresh.
    """
    from .scouting_refresh import fresh
    folder=database.parent/"scouting-evidence"/str(mid)
    try:
        rec=json.loads((folder/"refresh.json").read_bytes())
        if (rec["fixture"]==mid and not rec.get("staging_only")
                and re.fullmatch("[a-f0-9]{64}",rec["revision"])
                and re.fullmatch("[a-f0-9]{64}",rec["key"]) and fresh(folder,rec["key"])):
            return rec["revision"]
    except (OSError,ValueError,TypeError,KeyError):
        return


def active_sources(database,trials=TRIALS):
    """Preserve trial order and refresh one verified revision per fixture."""
    rows={}
    def include(folder,fixture=None):
        data=json.loads((folder/"manifest.json").read_bytes())
        mid=data.get("fixture")
        if type(mid)is not int or mid<=0 or fixture is not None and mid!=fixture:
            raise ValueError("invalid active fixture")
        if folder.parent.parent.name in ("scouting-reconstructions","scouting-intake") and folder.name!=data.get("revision"):
            raise ValueError("wrong active revision")
        rows.setdefault(mid,[]).append((folder,data.get("revision")))
    for manifest in sorted(Path(trials).glob("*/manifest.json")):
        mid=json.loads(manifest.read_bytes())["fixture"]
        if type(mid)is not int or mid<=0:raise ValueError("invalid fixture")
        root=database.parent/"scouting-reconstructions"/str(mid)
        include(root/selected(root) if (root/"active.txt").is_file() else manifest.parent,mid)
    for pointer in sorted((database.parent/"scouting-intake").glob("*/active.txt")):
        include(pointer.parent/selected(pointer.parent))
    # External replay imports have no worker pointer. Only an imported
    # revision currently selected by a verified report can join the batch.
    chosen={}
    for path in sorted((database.parent/"scouting-imports"/"revisions").glob("*/manifest.json")):
        if not re.fullmatch("[a-f0-9]{64}",path.parent.name):continue
        item=json.loads(path.read_bytes())
        mid=item.get("fixture")
        if type(mid)is not int or mid<=0:continue
        if mid not in chosen:chosen[mid]=reported_revision(database,mid)
        if chosen[mid]==path.parent.name==item.get("revision"):
            include(path.parent,mid)
    output=[]
    for mid,options in rows.items():
        if len(options)==1:
            output.append(options[0][0])
            continue
        revision=chosen[mid] if mid in chosen else reported_revision(database,mid)
        matches=[p for p,key in options if revision and key==revision and hash_file(p/"timeline.json")==key]
        if not matches:raise ValueError(f"duplicate active fixture {mid} without a verified report")
        # If both locations contain the same bytes, favour the original
        # reconstruction with its camera and recognition archive.
        output.append(matches[0])
    return output


class Contexts:
    """Reuse the role sample during a batch, with no long-lived read transaction."""
    def __init__(self,database):
        self.db=reader(database)
        self.database=Path(database)
        self.at=None
        self.rows=None

    def close(self):
        self.db.close()

    def get(self,mid):
        from .scouting_form import sample
        from .scout_evidence import report_context
        c=self.db
        c.execute("BEGIN")
        try:
            # data_version is only comparable on the same connection. Also
            # reset when a completed fixture becomes eligible, even when
            # no writer touched the file during a long offline import.
            version=c.execute("PRAGMA data_version").fetchone()[0]
            horizon=c.execute("""SELECT count(*) FROM fixtures WHERE status='complete'
                  AND is_forfeit=0 AND julianday(kickoff_utc)<julianday('now')""").fetchone()[0]
            if self.at!=(version,horizon):
                self.rows=sample(c)
                self.at=(version,horizon)
            from .scouting_withdrawals import active
            result=report_context(c,mid,history=self.rows)
            if blocked:=active(self.database,mid):
                result["withdrawn"]=blocked
            return result
        finally:
            c.rollback()


def chunks(folder,manifest,frames):
    """Verify every compressed block against the bound manifest before reuse."""
    count=0
    for start in range(0,frames//6*6,360):
        raw=folder/f"{start:06d}.json.gz"
        if hash_file(raw)!=manifest["blocks"][str(start)]:
            raise ValueError("recognition block checksum mismatch")
        count+=1
    if not count or count!=len(manifest["blocks"]):raise ValueError("wrong recognition block count")


def bound_appearance(database,meta,camera):
    """Reopen the exact scan referenced by an immutable reconstruction.

    The producer keys *new* scans by the complete reader version. A HUD
    change must not make an already bound set of ball peaks disappear or
    silently substitute a different scan. Validate every referenced chunk.
    """
    from .scouting_ball_scan import location,identity,read_block,BLOCK,digest
    proof=meta["scouting_provenance"]["appearance"]["checksum"]
    expected=identity(meta,camera)
    parent=location(database,meta)/"appearance"
    for path in sorted(parent.glob("*/manifest.json")):
        try:
            manifest=json.loads(path.read_bytes())
        except (ValueError,OSError):
            continue
        if digest(manifest)!=proof:
            continue
        spec=manifest["spec"]
        if (digest(spec)!=path.parent.name or any(spec.get(k)!=expected[k]
                for k in ("source","camera","hz","weights")) or not spec.get("reader")
                or not all(re.fullmatch(r"[a-f0-9]{64}",v) for v in spec["reader"])):
            raise ValueError("unbound ball appearance")
        n=spec["source"]["count"]*5
        blocks=manifest["blocks"]
        if n<=0 or set(blocks)!=set(map(str,range(0,n,BLOCK))):
            raise ValueError("incorrect ball block count")
        rows=[]
        for lo in range(0,n,BLOCK):
            rows.extend(read_block(path.parent/f"{lo:06d}.json.gz",
                    [path.parent.name,lo,min(n,lo+BLOCK)],blocks[str(lo)]))
        if len(rows)!=n:
            raise ValueError("incomplete appearance scan")
        return dict(rows=rows,checksum=proof)
    raise ValueError("unbound ball appearance")


def visual_key(database,meta,camera):
    """Check bits first. On a miss, the full readers validate content and timing.

    The report key includes the reader code. Only an earlier full validation
    using that same code and those exact bytes qualifies as a cache hit.
    """
    from .recovery_signals import active,digest
    from .recovery_screen import location as screen
    from .scouting_instruments import location as instruments
    from .scouting_caption_store import folder as labels
    spec=meta["scouting_provenance"]
    signals=active(database,meta)
    if not signals:raise ValueError("missing recognition signals")
    root,manifest=signals
    if not camera or manifest["spec"]["camera"]!=camera[1:] or digest(manifest)!=spec["signals"]:
        raise ValueError("wrong recognition or camera source")
    n=len(meta["frames"])
    chunks(root,manifest,n)
    inputs=dict(signals=digest(manifest))
    if proof:=spec.get("appearance"):
        bound_appearance(database,meta,camera[1:])
        inputs["appearance"]=proof
    for name,folder in (("screen",screen),("instruments",instruments)):
        if name=="instruments" and not spec.get(name):continue
        parent=folder(database,meta)
        checksum=selected(parent)
        if checksum!=spec.get(name):raise ValueError("wrong "+name+" source")
        inputs[name]=hash_file(parent/(checksum+".json.gz"))
    if spec.get("instruments"):
        extra=labels(database,meta,dict(checksum=spec["signals"]))
        if (extra/"active.txt").is_file():
            name=selected(extra)
            root=extra/name
            captions=json.loads((root/"manifest.json").read_bytes())
            proof=captions["spec"]
            if (digest(proof)!=name or proof["board"]!=spec["instruments"]
                    or proof["signals"]!=spec["signals"]):
                raise ValueError("wrong caption source")
            chunks(root,captions,n)
            inputs["captions"]=digest(captions)
            from .scouting_small_text import archive
            small=archive(database,meta,spec["signals"])
            if small:inputs["shirt_text"]=digest(small[1])
    return inputs
