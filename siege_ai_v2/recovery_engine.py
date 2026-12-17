"""Two-pass import with a pinned primary, verified evidence and atomic activation.

Re-running an import may change the solver or the report. It must not train
on a previous second pass or silently change its source window.
"""
from pathlib import Path
import json
import re
import tempfile
from .revision import publish,encode
from .recovery_benchmark import read
from .scouting_refresh import digest
from .scouting_contacts import measurement_files,measurement_folder
from .scouting_name_scan import guard


def revision(root,name):
    if not isinstance(name,str) or not re.fullmatch("[a-f0-9]{64}",name):
        raise ValueError("invalid active reconstruction")
    src=root/name
    if digest(src/"timeline.json")!=name:raise ValueError("damaged reconstruction")
    return src


def current(root):
    path=root/"active.txt"
    if path.is_file():return revision(root,path.read_text(encoding="ascii"))


def activate(root,target):
    if target.parent!=root or revision(root,target.name)!=target:raise ValueError("wrong reconstruction root")
    tmp=root/"active.partial"
    tmp.write_text(target.name,encoding="ascii")
    tmp.replace(root/"active.txt")


def camera_hashes(primary,data):
    if not (files:=measurement_files(primary,data)):raise ValueError("missing camera measurements")
    return {p.name:digest(p) for p in files[1:]}


def verify_parent(primary,data):
    if not data.get("source_screen"):return
    p=data["scouting_provenance"]
    if ("primary" in p or data["source_screen"]!=json.loads((primary.parent/"source.json").read_bytes())
            or p["camera_blocks"]!=camera_hashes(primary,data)):
        raise ValueError("the primary must use the original camera and radar archives")
    if assist:=data.get("radar_retry"):
        key=assist.get("key")
        if (not isinstance(key,str) or not re.fullmatch("[a-f0-9]{64}",key)
                or digest(primary.parent/f"hud-{key}.npz")!=assist.get("digest")):
            raise ValueError("the original low-opacity radar block is missing or damaged")


def decide(stats):
    """Promote only a stable improvement on the primary timeline.

    Motion tests include unsupported guides. The denominator includes every
    original active tick. A dropped tick is a loss even during a camera cut.
    """
    r=stats["paired"]
    motion=stats["final"]["motion"]
    if motion["player_jumps"] or motion["ball_jumps"]:
        return "motion discontinuity"
    if r["lost_live"]:return "lost active samples"
    if r["all"]["after"]<r["all"]["before"]:return "less simultaneous support"
    for side in ("players","ball"):
        if r[side]["after"]+max(2,.005*r[side]["before"])<r[side]["before"]:
            return "less "+side+" support"
    if r["spatial"]["players"]["direct_after"]<.98*r["spatial"]["players"]["direct_before"]:
        return "fewer measured players"
    return "accepted"


def stage(root,data,stats):
    with tempfile.TemporaryDirectory(dir=root) as work:
        folder=Path(work)/"replay"
        folder.mkdir()
        record=publish(folder,data)
        (folder/"evaluation.json").write_bytes(encode(stats))
        target=root/record["revision"]
        if not target.exists():folder.rename(target)
        if read(target)[1]!=target.name:raise ValueError("damaged reconstruction")
    return target


def evidence(db,primary,data,weights=None,*,online,aux=None,overlap=None):
    from .recovery_signals import load,collect,version
    from .recovery_screen import load as graphics,collect as screens
    from .recovery_field import collect as lines,load as field
    from . import scouting_instruments as panels
    signals=load(db,data,source=primary)
    if (signals is None or signals["spec"]["reader"]!=version() or
            weights and not aux and signals["spec"]["weights"]!=digest(weights)):
        if not online:raise FileNotFoundError("missing current camera and radar signals")
        collect(db,primary,data,weights=weights,overlap=overlap)
    signals=load(db,data,include_radar=aux is None,source=primary)
    if weights and aux is None and signals["spec"]["weights"]!=digest(weights):
        raise ValueError("wrong recovery radar weights")
    screen=graphics(db,data)
    if screen is None and online:screen=screens(db,data)
    if not screen:raise FileNotFoundError("missing scoreboard graphics pass")
    instruments=panels.load(db,data)
    if instruments is None and online:instruments=panels.collect(db,data,signals)
    if not instruments:raise FileNotFoundError("missing game instrument pass")
    signals["instruments"]=instruments
    from . import recovery_flags
    marks=recovery_flags.load(db,data,instruments)
    if marks is None and online:marks=recovery_flags.collect(db,data,instruments)
    if marks is None:raise FileNotFoundError("missing set piece geometry")
    signals["flags"]=marks["flags"]
    signals["flag_checksum"]=marks["checksum"]
    if online:
        prepared=overlap.geometry(data) if overlap is not None and overlap.bound else None
        if prepared is not None:overlap.pulse(72, "Calibrating the pitch")
        lines(db,data,prepared=prepared)
    geometry=field(db,data)
    if geometry is None:raise FileNotFoundError("missing camera geometry")
    from .recovery_appearance import select
    select(db,data,primary,signals,online)
    if data.get("source_screen"):
        from .scouting_spot_scan import acquire
        signals["spot"]=acquire(db,data,instruments,online)
    return signals,screen,geometry


def build(primary,root,data,base,records,signals,screen,geometry,raw,*,weights,peer=None,changes=None,source_edges=None,
          clock=None):
    from .recovery_solver import reconstruct
    from .scouting_intake import solver_version
    from .state_capture import load
    guard()
    code=solver_version()
    camera=camera_hashes(primary,data)
    if list(camera.values())!=signals["spec"]["camera"]:
        raise ValueError("camera changed during recognition")
    rows=load(data,measurement_folder(primary))
    solved,stats=reconstruct(data,records,rows,guard,signals=signals,original=raw,peer=peer,
                             changes=changes,field=geometry,screen=screen,source_edges=source_edges,clock=clock)
    guard()
    if solver_version()!=code or digest(primary/"timeline.json")!=base or camera_hashes(primary,data)!=camera:
        raise ValueError("source or solver changed during reconstruction")
    provenance=dict(solver=code,primary=base,camera_blocks=camera,
        capture=data.get("scouting_provenance",{}).get("capture"),
        signals=signals["checksum"],field=geometry["checksum"],screen=screen["checksum"],
        instruments=signals["instruments"]["checksum"],flags=signals["flag_checksum"],
        weights=digest(weights))
    if extra:=signals.get("appearance"):
        provenance["appearance"]=dict(checksum=extra["checksum"],decision=extra["decision"])
        stats["appearance"]=extra["decision"]
    if signals.get("spot"):provenance["spot"]=signals["spot"]["checksum"]
    solved["scouting_provenance"]=provenance
    stats["decision"]=decide(stats)
    stats["solver"]=code
    target=stage(root,solved,stats)
    print("Joint reconstruction",data["id"],stats["decision"],stats["final"],flush=True)
    return target,stats

def import_match(db,spec,root,*,force=False,online=True,commit=True,overlap=None):
    """Reuse the immutable primary run as the first hypothesis, including its fades."""
    from .scouting_intake import reconstruct as primary_solve,solver_version,load
    guard()
    last=current(root)
    primary=None
    finished=None
    if last:
        saved,_=read(last)
        prov=saved["scouting_provenance"]
        if prov.get("primary"):
            primary=revision(root,prov["primary"])
            if prov["solver"]==solver_version():finished=last
        else:primary=last
    if primary is None:
        resume=root/"primary.txt"
        if resume.is_file():primary=revision(root,resume.read_text(encoding="ascii"))
    if primary is None:
        if not online:raise FileNotFoundError("missing primary run")
        primary=primary_solve(spec,root,activate=False,overlap=overlap)
    data,base=read(primary)
    verify_parent(primary,data)
    if base!=primary.name:raise ValueError("unbound baseline")
    source,_,capture_cuts,raw,_=load(spec,root)
    if not (root/"primary.txt").is_file():
        temp=root/"primary.partial"
        temp.write_text(base,encoding="ascii")
        temp.replace(root/"primary.txt")
    if data["source_screen"]!=source:raise ValueError("changed intake")
    layout=source["layout"]
    if layout not in ("triangles","discs","white"):raise ValueError("unsupported radar layout")
    weights=Path(__file__).with_name("models")/f"recovery-{layout}-v1.pt"
    signals,screen,geometry=evidence(db,primary,data,weights,online=online,overlap=overlap)
    extra=signals.get("appearance")
    appearance=dict(checksum=extra["checksum"],decision=extra["decision"]) if extra else None
    if (finished and not force and prov.get("appearance")==appearance
            and prov.get("spot")== (signals.get("spot") or {}).get("checksum") and all(prov[k]==v for k,v in (
            ("signals",signals["checksum"]),("screen",screen["checksum"]),
            ("instruments",signals["instruments"]["checksum"]),
            ("flags",signals["flag_checksum"]),
            ("field",geometry["checksum"]),("weights",digest(weights))))):
        return finished
    if overlap is not None:overlap.pulse(76, "Combining player and ball tracks")
    target,stats=build(primary,root,data,base,signals["radar"],signals,screen,geometry,raw,weights=weights,
                       source_edges=capture_cuts)
    if stats["decision"]!="accepted":
        # A first-pass report remains possible if the second pass does not
        # meet the motion and paired support checks. Never replace a good run.
        target=last or primary
    if commit and target!=last:activate(root,target)
    return target
