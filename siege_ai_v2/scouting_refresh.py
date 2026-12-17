"""Refresh local scouting reports from immutable trial exports. Run again to resume."""
import argparse
from contextlib import closing,nullcontext
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import shutil
import tempfile
import time

from .scouting_audit import DB, reader
from .scouting_report_cache import Contexts,active_sources,key as input_key,visual_key
from .scout_evidence import publish
from .scouting_lobby import sources as lobby_sources
from .scouting_contacts import measurement_files
from .scouting_links import blocks
from .scouting_continuity import sources as controller_sources


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


VIEW=("scout_evidence.html","shadow_review.html","scouting_board.css","scouting_board.js",
      "scouting_sheet.js","scouting_annotations.js","scouting_controller.js")


def engine_hash():
    modules = ("scouting_actions.py","scouting_space.py","scouting_profiles.py","scout_evidence.py",
               "scouting_refresh.py","scouting_report_cache.py","recovery_appearance.py","scouting_ball_scan.py",
               "scouting_identity.py","scouting_lobby.py","scouting_contacts.py",
               "scouting_links.py","kit_neighbours.py","state_observations.py","scouting_response.py","lane_review.py",
               "scouting_continuity.py","scouting_marker_identity.py",
               "scouting_opportunities.py","scouting_crossings.py","recovery_roles.py","recovery_focus.py",
               "recovery_overlay.py","recovery_signals.py","recovery_screen.py","source_alignment.py",
               "scouting_control.py","scouting_broadcast.py","scouting_instruments.py",
               "scouting_observation.py","scouting_pitch.py","scouting_tactics.py",
               "scouting_caption.py","scouting_caption_store.py","scouting_small_text.py","scouting_palette.py","scouting_sample.sql",
               "scouting_moments.py","scouting_sequences.py","scouting_form.py","scouting_summary.py",
               "scouting_incidents.py","scouting_structure.py","scouting_scout.py","scouting_press.py",
               "scouting_details.py","scouting_redirects.py","scouting_context.py","scouting_withdrawals.py",
               "scouting_matchups.py","scouting_focus.py","scouting_shots.py")
    return sha256("".join(digest(Path(__file__).with_name(k)) for k in modules).encode()).hexdigest()


def view_hash():
    return input_key({name:digest(Path(__file__).with_name(name)) for name in VIEW})


def fresh(folder, key):
    try:
        record=json.loads((folder/"refresh.json").read_bytes())
        return (record["key"]==key and "index.html" in record["files"]
                and all(Path(name).name==name and digest(folder/name)==checksum
                        for name,checksum in record["files"].items()))
    except (OSError,ValueError,TypeError,KeyError,AttributeError):
        return False


def archive(folder, target):
    """Keep immutable, independently usable reports before promoting a new one."""
    record=json.loads((folder/"refresh.json").read_bytes())
    key=record["key"]
    if len(key)!=64 or any(c not in "0123456789abcdef" for c in key) or not fresh(folder,key):
        raise ValueError("invalid report snapshot")
    history=target/"history"
    history.mkdir(exist_ok=True)
    dest=history/key
    if dest.exists():
        if not fresh(dest,key) or json.loads((dest/"refresh.json").read_bytes())!=record:
            raise ValueError("report archive conflict")
        return dest
    with tempfile.TemporaryDirectory(dir=history) as tmp:
        stage=Path(tmp)/"snapshot"
        stage.mkdir()
        for name in [*record["files"],"refresh.json"]:
            shutil.copyfile(folder/name,stage/name)
        if not fresh(stage,key):
            raise ValueError("snapshot changed during copy")
        stage.rename(dest)
    return dest


def report_inputs(database,source,meta):
    """Rebind the exact visual inputs used in the active reconstruction."""
    spec=meta.get("scouting_provenance") or {}
    if not spec.get("signals"):return {}
    from .recovery_signals import load
    from .recovery_screen import load as graphics
    signals=load(database,meta,source=source)
    screen=graphics(database,meta)
    if (not signals or signals["checksum"]!=spec["signals"] or not screen
            or screen["checksum"]!=spec["screen"]):
        raise ValueError("the reconstruction and recognition evidence do not match")
    if proof:=spec.get("appearance"):
        from .scouting_report_cache import bound_appearance
        extra=bound_appearance(database,meta,signals["spec"]["camera"])
        if not extra or extra["checksum"]!=proof["checksum"]:
            raise ValueError("the appearance observations do not match")
        signals["appearance"]=dict(extra,decision=proof["decision"])
    if spec.get("instruments"):
        from .scouting_instruments import load as instruments
        board=instruments(database,meta)
        if not board or board["checksum"]!=spec["instruments"]:
            raise ValueError("missing source panel evidence")
        signals["instruments"]=board
        from .scouting_caption_store import load as captions
        extra=captions(database,meta,signals)
        if extra is not None:
            if extra["spec"]["board"]!=board["checksum"]:
                raise ValueError("the labels and game panels are from different observations")
            from .scouting_small_text import load as small_text
            extra_text=small_text(database,meta,signals)
            if extra_text:
                # Both passes see the same instant. The shirt matcher
                # consolidates nearby positions before counting votes.
                extra=dict(extra,readings=extra["readings"]+extra_text["readings"])
            signals["captions"]=extra
    return dict(signals=signals,screen=screen)


def prior_analysis(folder,model,revision,fixture):
    """Reuse a full report only if its revision, inputs and all files still verify."""
    try:
        rec=json.loads((folder/"refresh.json").read_bytes())
        if (rec.get("analysis")!=model or rec["fixture"]!=fixture or rec["revision"]!=revision
                or rec.get("staging_only") or not fresh(folder,rec["key"])):return
        raw=(folder/"index.html").read_text(encoding="utf8")
        payload=json.JSONDecoder().raw_decode(raw.split("const data=",1)[1])[0]
        if payload["revision"]==revision and payload["id"]==fixture:return rec,payload
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError):
        return


def restore_snapshot(folder,stage,key,analysis,view,context,revision,fixture):
    """Undo can return to an existing report. Preserve the exact agreed bytes."""
    saved=folder/"history"/key
    if not saved.exists():
        return
    hit=prior_analysis(saved,analysis,revision,fixture)
    if not hit:
        raise ValueError("unverifiable prior report")
    record,payload=hit
    if (record["key"]!=key or record.get("context")!=context or record.get("view")!=view
            or input_key([analysis,view])!=key or not {"index.html","home.html","away.html"}<=record["files"].keys()):
        raise ValueError("prior report does not match these inputs")
    del payload,hit
    stage.mkdir(parents=True)
    for name,value in record["files"].items():
        if (name!="insights.json" and not name.endswith(".html")) or (saved/name).is_symlink():
            raise ValueError("unexpected file in prior report")
        shutil.copyfile(saved/name,stage/name)
        if digest(stage/name)!=value:
            raise ValueError("prior report changed during copy")
    return record


def inputs(database,source,meta,manifest):
    cards=[digest(p) for p in lobby_sources(meta,source.parent.parent)]
    if source.parent.parent.name=="scouting-reconstructions":
        cards.append(digest(source.parent/"scoreboard.json"))
    camera=[digest(p) for p in measurement_files(source,meta)]
    if meta.get("scouting_provenance",{}).get("signals"):
        visual=visual_key(database,meta,camera)
    else:
        visual=dict(names=[digest(p) for p in blocks(source,manifest["revision"])],
                    markers=[digest(p) for p in controller_sources(source,manifest["revision"])])
    return input_key(dict(manifest=manifest,cards=cards,camera=camera,visual=visual))


def refresh(database,sources,paused=lambda: False,*,contexts=None):
    root=database.parent/"scouting-evidence"
    root.mkdir(exist_ok=True)
    results=[]
    # OS-backed SQLite lock is released on process death. An interrupted worker
    # never leaves a permanent busy flag or promotes a partial HTML page.
    with closing(sqlite3.connect(root/"refresh.sqlite",timeout=0)) as lock:
        lock.execute("BEGIN EXCLUSIVE")
        batch=nullcontext(contexts) if contexts is not None else closing(Contexts(database))
        with tempfile.TemporaryDirectory(dir=root) as tmp,batch as context_reader:
            copy=Path(tmp)/"source.sqlite"
            engine,view=engine_hash(),view_hash()
            seen=set()
            for source in sources:
                if paused():
                    results.append(dict(status="paused"))
                    break
                start=time.monotonic()
                try:
                    manifest=json.loads((source/"manifest.json").read_bytes())
                    mid=manifest["fixture"]
                    if type(mid)!=int or mid<=0 or mid in seen:
                        raise ValueError("invalid or duplicate fixture")
                    seen.add(mid)
                    if digest(source/"timeline.json")!=manifest["revision"]:
                        raise ValueError("timeline checksum mismatch")
                    meta=json.loads((source/"timeline.json").read_bytes())
                    if meta.get("persistent_slots"):
                        if mid!=meta["id"]:raise ValueError("fixture changed")
                        context=context_reader.get(mid)
                        dbkey=input_key(context)
                    else:
                        # Legacy exporters can consult additional database fields.
                        context=None
                        if not copy.exists():
                            with closing(reader(database)) as c,closing(sqlite3.connect(copy)) as dst:c.backup(dst)
                        dbkey=digest(copy)
                    sources_key=inputs(database,source,meta,manifest)
                    analysis=input_key([engine,dbkey,sources_key])
                    key=input_key([analysis,view])
                    target=root/str(mid)
                    if fresh(target,key):
                        archive(target,target)
                        results.append(dict(fixture=mid,status="cached",seconds=round(time.monotonic()-start,3)))
                        continue
                    stage=copy.parent/"scouting-evidence"/str(mid)
                    # Legacy exports can contain only a static page, without
                    # the embedded report required by restore_snapshot.
                    saved=(restore_snapshot(target,stage,key,analysis,view,dbkey,manifest["revision"],mid)
                           if meta.get("persistent_slots") else None)
                    prior=None if saved else prior_analysis(target,analysis,manifest["revision"],mid)
                    if saved:
                        counts=saved.get("identity_intervals") or {}
                    elif prior:
                        from .scout_evidence import render
                        prev,payload=prior
                        stage.mkdir(parents=True)
                        for name in prev["files"]:
                            if name!="index.html":shutil.copyfile(target/name,stage/name)
                        (stage/"index.html").write_text(render(payload),encoding="utf8")
                        counts=prev.get("identity_intervals") or {}
                        del payload,prior
                    else:
                        options=report_inputs(database,source,meta)
                        if context is not None:options["context"]=context
                        counts=publish(source,copy,**options)
                        del options
                    if paused():
                        results.append(dict(fixture=mid,status="paused"))
                        break
                    if (inputs(database,source,meta,json.loads((source/"manifest.json").read_bytes()))!=sources_key
                           or context is not None and input_key(context_reader.get(mid))!=dbkey):
                        raise ValueError("source or fixture changed while rendering")
                    del meta
                    files={p.name:digest(p) for p in stage.glob("*.html")}
                    if (stage/"insights.json").exists():files["insights.json"]=digest(stage/"insights.json")
                    if (not {"home.html","away.html","index.html"}<=files.keys()
                            or manifest["revision"].encode() not in (stage/"index.html").read_bytes()
                            or digest(source/"timeline.json")!=manifest["revision"]):
                        raise ValueError("inconsistent report")
                    target.mkdir(exist_ok=True)
                    record=dict(key=key,analysis=analysis,view=view,context=dbkey,
                                fixture=mid,revision=manifest["revision"],files=files,
                                identity_intervals=counts or {})
                    temp=stage/"refresh.json"
                    temp.write_text(json.dumps(record,sort_keys=True),encoding="utf8")
                    if (target/"refresh.json").exists():
                        try:
                            previous=json.loads((target/"refresh.json").read_bytes())["key"]
                        except (ValueError,TypeError,KeyError):
                            previous=None
                        if previous and fresh(target,previous):
                            archive(target,target)
                    archive(stage,target)
                    for name in sorted(files,key=lambda k:k=="index.html"):
                        (stage/name).replace(target/name)
                    temp.replace(target/"refresh.json")
                    results.append(dict(fixture=mid,status="built",seconds=round(time.monotonic()-start,2)))
                except (OSError,ValueError,TypeError,KeyError,sqlite3.Error) as exc:
                    results.append(dict(source=str(source),status="failed",reason=str(exc)))
        lock.commit()
    return results


if __name__=="__main__":
    from .hls_streamer import is_fc27_running
    parser=argparse.ArgumentParser()
    parser.add_argument("sources",nargs="*",type=Path)
    parser.add_argument("--db",type=Path,default=DB)
    args=parser.parse_args()
    sources=args.sources or active_sources(args.db)
    if not sources:
        parser.error("no revisions found")
    results=refresh(args.db,sources,is_fc27_running)
    print(json.dumps(results))
    if any(r["status"]=="failed" for r in results):
        raise SystemExit(1)
    if results[-1]["status"]=="paused":
        raise SystemExit(75)
