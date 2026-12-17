"""Source-bound public broadcast intake. Never publishes a player rating."""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import tempfile
import sqlite3
import time
from pathlib import Path
import numpy as np
from .scouting_audit import DB,reader
from .scout_evidence import roster,validate_cues
from .scouting_name_scan import guard
from .scouting_refresh import digest


def register(db,fixture,vod,start,duration,tags):
    if (type(fixture)!=int or fixture<=0 or type(start)!=int or not 0<=start<864000
            or type(duration)!=int or not 480<=duration<=1800 or not isinstance(vod,str)
            or not vod.isascii() or not vod.isdigit() or len(vod)>16 or int(vod)==0
            or len(tags)!=2 or tags[0]==tags[1]
            or any(not t.isascii() or not t.isalnum() or not 2<=len(t)<=4 for t in tags)):
        raise ValueError("invalid broadcast window or score tags")
    with closing(reader(db)) as c:
        people=roster(c,fixture)
        f=c.execute("""SELECT * FROM fixtures WHERE match_id=? AND status='complete'
            AND is_forfeit=0 AND julianday(kickoff_utc)<julianday('now')""",(fixture,)).fetchone()
        if not f or len(people)!=22:
            raise ValueError("missing completed fixture or full lineup")
        teams=[f["home_team"],f["away_team"]]
        if teams[0]==teams[1] or any(sum(p["club"]==k for p in people)!=11 for k in teams):
            raise ValueError("invalid side membership")
        spec=dict(mid=fixture,vod=vod,start=start,duration=duration,tags=list(tags),
                  teams=teams,expected=[f["home_score"],f["away_score"]],fps=6,
                  lineup=sorted([p["uid"],p["club"]] for p in people))
    return spec


def source_key(spec):
    return sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest()


def location(db,spec):
    return db.parent/"scouting-intake"/source_key(spec)


def version(files):
    base=Path(__file__).parent
    return sha256("".join(digest(base/name) for name in sorted(files)).encode()).hexdigest()


def capture_version(*,legacy_seek=False,legacy_transfer=False,legacy_hud=False,legacy_stream=False):
    files=["models/"+name+"-v1.pt" for name in ("pair-discs","camera-players",
        "ball-motion","seven-triangles","pair-triangles","red-triangles")]+\
        ["state_capture.py","coverage.py","hls_streamer.py","pair_shapes.py","temporal_ball.py",
         "fast_players.py","temporal_radar.py"]
    if not legacy_seek:files.append("source_alignment.py")
    if not (legacy_seek or legacy_transfer):
        files+=["scouting_capture.py","pixel_evidence.py","second_camera.py",
                "field_registration.py","radar_observations.py"]
        if legacy_hud or legacy_stream:
            # Previously accepted camera and marking readers before the
            # scheduling split. Model weights and the rest of the bundle
            # still have to match, as does each stored measurement checksum.
            previous={"scouting_capture.py":(
                "c33c7dbac3deeb2d3c46a2a8c8039d1cd31f81bfab2db166aff7876a168d8555" if legacy_hud else
                "3dc5ef03d7ded70238a004c40c374938057d34b2ef2a724c9dae62a533336ce2"),
                "field_registration.py":"a477c7bcbfe4a5c9d68d2ee8998811ef7a980faddfa81964936050cf541b10a4"}
            return sha256("".join(previous.get(k) or digest(Path(__file__).parent/k)
                                  for k in sorted(files)).encode()).hexdigest()
        return version(files+["scouting_preview.py"])
    # Accept only the pre-pipeline reader whose numerical outputs were checked
    # against the packed-byte transfer. A later model edit must invalidate it.
    if digest(Path(__file__).with_name("temporal_ball.py"))!="a9552a7685d0c285729c1d6123abc4177424e4ee30dbe94f4b7257549adcfdd9":
        return "incompatible"
    previous={"temporal_ball.py":"c5d8f1bebe8fb4ad20ffe1b165a034f9be96b137bc3b1f384691ac1cd6cc6e28"}
    if legacy_seek:
        previous.update({"state_capture.py":"d3e0a28cf1a407925a9f4fabccc3a7e7f16f29096201701e7bb84d1768686ccd",
                         "hls_streamer.py":"62248422a2d7f5162cb005e118e93baea157aff53ab2e6099dc3d9a79c907848"})
    return sha256("".join(previous.get(k) or digest(Path(__file__).parent/k)
                          for k in sorted(files)).encode()).hexdigest()


def white_version():
    return version(["recovery_white.py","classic_radar.py","radar_observations.py","models/flat-radar-v2.pt"])


def adapter_version():
    return version(["scouting_hud.py","perspective_radar.py","pair_shapes.py","temporal_radar.py",
                    "radar_observations.py","models/pair-triangles-v1.pt"])


def solver_version():
    return version([p.name for p in Path(__file__).parent.glob("state_*.py")]+
        ["models/recovery-discs-v1.pt","models/recovery-triangles-v1.pt",
         "models/recovery-white-v1.pt","recovery_white.py","scouting_radar_retry.py",
         "scouting_hud.py","perspective_radar.py","scouting_overlap.py","scouting_block_reader.py",
         "models/ball-dark-v1.pt","scouting_ball_scan.py","recovery_appearance.py","camera_ball.py",
         "scouting_spot_scan.py","recovery_spot.py","recovery_placed.py","recovery_short_throw.py",
         "recovery_engine.py","recovery_solver.py","recovery_radar.py","recovery_overlay.py",
         "recovery_field.py","recovery_geometry.py","recovery_fusion.py","recovery_touchline.py",
         "recovery_pair.py","recovery_phases.py","recovery_routes.py","recovery_air.py","recovery_team.py",
         "recovery_signals.py","recovery_screen.py","recovery_ctc.py","scouting_instruments.py","source_alignment.py",
         "recovery_rebound.py","recovery_clearance.py","recovery_penalty.py","star_identity.py","recovery_flags.py",
         "recovery_challenge.py","recovery_restart.py","recovery_launch.py","recovery_gameplay.py",
         "recovery_estimate.py","models/recovery-context-v1.npz","recovery_throw.py","recovery_finishes.py",
         "recovery_archive.py","scouting_actions.py",
         "pitch_cues.py","dual_tracking.py","field_registration.py","anonymous_projection.py",
         "turf_motion.py","fixture_trials.py","scouting_controller_scan.py","scouting_name_scan.py",
         "scouting_nameplates.py","overhead.py"]+
        ["game_state.py","fixture_camera.py","pitch_first.py","build_pitch_first.py",
         "solo_radar.py","scouting_intake.py","scouting_pose.py","continuous_replay.py","check_continuous_replay.py"])


def check(spec,coverage,n):
    if (n!=spec["duration"]*6 or coverage.get("verified") is not True or
            coverage["scoreboard"]!=spec["tags"] or coverage.get("clock_reset")):
        raise ValueError("wrong clubs, incomplete clock or interrupted broadcast")
    match=dict(zip(("home_team","away_team","home_score","away_score"),spec["teams"]+spec["expected"]))
    raw=dict(spec,coverage=coverage,frames=n)
    d=dict(spec,id=spec["mid"],frames=range(n))
    validate_cues(raw,d,match)
    return raw


def capture(spec,root):
    import torch,cv2
    from .hls_streamer import resolve_twitch_hls_url
    from .scouting_preview import preview
    from .solo_radar import Capture
    from .coverage import inspect_broadcast
    guard()
    root.mkdir(parents=True,exist_ok=True)
    cv2.setNumThreads(1)
    torch.set_num_threads(2)
    url,_=resolve_twitch_hls_url(spec["vod"],prefer_height=720)
    def progress(stage,pct,msg):
        guard()
        if "000/" in msg:print(msg,flush=True)
    radar=Capture(extensions=True,detect_layout=True)
    log=[]
    with preview(url,spec["start"],spec["duration"],radar) as samples:
        ing,coverage=inspect_broadcast(samples,6,spec["vod"],*spec["teams"],spec["tags"],progress,board_log=log)
        frames=samples.finish()
    print("Source",len(frames),{k:coverage.get(k) for k in ("verified","clock_bins","last_score","scoreboard","clock_complete","live_seconds")},flush=True)
    (root/"screen.json").write_text(json.dumps(dict(spec=spec,coverage=coverage,readings=log)),encoding="utf8")
    raw=check(spec,coverage,len(frames))
    if radar.enabled:
        rows=radar.finish(len(frames))
    elif not radar.error:
        from .scouting_hud import read as alternate
        fingerprint=adapter_version()
        mode,rows=alternate(frames,ing.live_frame_mask,guard)
        if mode:
            if fingerprint!=adapter_version():raise ValueError("radar changed during capture")
            radar.layout="triangles"
            raw.update(hud_adapter=mode,hud_reader=fingerprint)
            print("Registered alternate HUD",mode,flush=True)
        else:
            from .recovery_white import read
            fingerprint=white_version()
            rows=read(frames,ing.live_frame_mask,guard)
            if fingerprint!=white_version():raise ValueError("radar changed during capture")
            raw["hud_reader"]=fingerprint
            radar.layout="white"
    else:
        raise ValueError("primary radar failed")
    if not rows:
        raise ValueError("incomplete radar observations")
    values=dict(live=ing.live_frame_mask,cuts=ing.cut_frames)
    for label,seq in (("primary",rows),("fade",radar.extra)):
        if len(seq)==len(frames):
            values[label]=np.concatenate(seq)
            values[label+"_offsets"]=np.cumsum([0]+list(map(len,seq)))
    tmp=root/"radar.partial"
    with tmp.open("wb") as stream:
        np.savez_compressed(stream,**values)
    tmp.replace(root/"radar.npz")
    raw.update(layout=radar.layout,checksum=digest(root/"radar.npz"))
    tmp=root/"source.partial"
    tmp.write_text(json.dumps(raw),encoding="utf8")
    tmp.replace(root/"source.json")
    print("Captured",spec["mid"],radar.layout,root,flush=True)



def load(spec,root):
    source=json.loads((root/"source.json").read_bytes())
    if "hud_adapter" in source:
        from .scouting_hud import MODES
        if (source["hud_adapter"] not in MODES or source["layout"]!="triangles"
                or source.get("hud_reader")!=adapter_version()):
            raise ValueError("incorrect HUD registration")
    if source.get("layout")=="white" and source.get("hud_reader")!=white_version():
        raise ValueError("white opponent reader has changed")
    if any(source[k]!=v for k,v in spec.items()) or digest(root/"radar.npz")!=source["checksum"]:
        raise ValueError("unbound radar archive")
    check(spec,source["coverage"],source["frames"])
    with np.load(root/"radar.npz",allow_pickle=False) as data:
        live=data["live"].tolist()
        cuts=set(map(int,data["cuts"]))
        if len(live)!=source["frames"] or any(t<0 or t>len(live) for t in cuts):
            raise ValueError("invalid active mask")
        def unpack(k):
            offsets=data[k+"_offsets"]
            points=data[k]
            if (len(offsets)!=len(live)+1 or offsets[0]!=0 or offsets[-1]!=len(points)
                    or (np.diff(offsets)<0).any()):
                raise ValueError("invalid radar offsets")
            return np.split(points,offsets[1:-1])
        primary=unpack("primary")
        if source.get("hud_adapter"):
            from .scouting_hud import confirmed
            if not confirmed(primary,live,source["hud_adapter"]):
                raise ValueError("unsupported radar layout")
        return source,live,cuts,primary,unpack("fade") if "fade" in data else None


def camera(spec,root,*,overlap=None):
    from .state_capture import load as read
    from .scouting_capture import capture as measure
    meta=dict(vod=spec["vod"],start=spec["start"],frames=range(spec["duration"]*6))
    if (root/"source.json").is_file():
        meta["source_screen"]=json.loads((root/"source.json").read_bytes())
    path=root/"measurements"
    guard()
    try:
        return read(meta,path)
    except FileNotFoundError:
        measure(meta,path,heartbeat=overlap.pulse if overlap is not None else guard,overlap=overlap)
        return read(meta,path)


def lobby(db,spec,root):
    """Keep opening cards bound to one fixture even for multi-match streams."""
    from .lobby import probe,resolve,roster as participants
    from .lobby_scroll import sequence,samples
    from .vpg_handles import lookup,install
    from .auto_queue import vpg_get
    from .hls_streamer import resolve_twitch_hls_url
    dest=root/"lobby.json"
    payload=None
    if dest.exists():
        payload=json.loads(dest.read_bytes())
        if payload["spec"]!=spec:
            raise ValueError("unbound lobby evidence")
        if payload.get("version")==2:
            return payload["lobby"]
    guard()
    with closing(reader(db)) as src,closing(sqlite3.connect(":memory:")) as c:
        src.backup(c)
        install(c)
        players=participants(c,spec["mid"],spec["teams"])
        if len(players)!=22:
            raise ValueError("lineup changed")
        url,_=resolve_twitch_hls_url(spec["vod"],prefer_height=720)
        readings=json.loads((root/"source.json").read_bytes())["coverage"]["clock_timeline"]
        first=next((t for t,clock in readings if clock<240),0)
        offset=spec["start"]+int(first)
        handles=None
        def names():
            nonlocal handles
            if handles is None:
                handles=lookup(c,players,vpg_get,guard,budget_s=24)
            return handles
        result=payload["lobby"] if payload else probe(url,offset,players,guard,names)
        if result and len(result["times"])==1:
            # One reading is a location hint. Re-read independent windows without
            # counting the original observation twice.
            lo=max(0,min(int(result["times"][0])-5,offset-12))
            votes=samples(sequence(url,lo,min(12,offset-lo)),guard,seconds=2)
            if len(votes)>=2:
                retry=resolve(votes,players,names())
                if retry and retry["side"]==result["side"]:
                    result=dict(retry,method="focused-scroll",durations=[2]*len(votes))
        tmp=root/"lobby.partial"
        tmp.write_text(json.dumps(dict(spec=spec,lobby=result,offset=offset,version=2)),encoding="utf8")
        tmp.replace(dest)
        return result


def scene_inputs(spec,root):
    from .solo_radar import build
    from .pitch_first import Scene
    from .field_registration import DEFAULT
    source,live,cuts,points,fade=load(spec,root)
    retry=None
    if source["layout"]=="white":
        from .recovery_white import validate
        from .recovery_radar import tracks
        validate(points,live)
        result=build(points,live,cuts,selection=tracks,refine=False)
    elif source.get("hud_adapter"):
        from .recovery_radar import tracks
        result=build(points,live,cuts,selection=tracks,refine=False)
    else:
        result=build(points,live,cuts,extra=fade,temporal=source["layout"]=="discs")
    if not result:
        # A weak initial reconstruction need not prevent the temporal reader
        # from seeing the match. The full solve will start from the original
        # primary detections, so a peak is never counted a second time.
        from .scouting_radar_retry import retry as auxiliary
        from .recovery_fusion import combine
        from .recovery_radar import tracks
        print("Recovering low-opacity player markers",flush=True)
        extra,retry=auxiliary(spec,source,root)
        points,diagnostic=combine(points,extra,live,cuts)
        result=build(points,live,cuts,selection=tracks,refine=False)
        retry["fusion"]=diagnostic
    if not result:
        raise ValueError("insufficient two-sided radar evidence")
    radar=[[[p[:3] for p in side if p[3]>0] for side in f] for f in result["frames"]]
    scene=Scene(radar,[[[],[]] for _ in live],[None]*len(live),result["ball"],live,cuts,dict(DEFAULT),
                peer={},stops=set(),flight=set(),contacts=set())
    d=dict(schema=2,id=spec["mid"],vod=spec["vod"],start=spec["start"],fps=6,
           title=" vs ".join(spec["teams"]),roles={},anonymous=True,queue=[],analysis_eligible=False,
           episodes=[],sensor_mode="radar",source_screen=source,
           frames=[dict(live=ok,cut=i in cuts,control="unknown",team=[],other=[],ball=None)
                   for i,ok in enumerate(live)])
    if retry:d["radar_retry"]=retry
    return scene,d,points


def reconstruct(spec,root,*,activate=True,overlap=None):
    import copy
    from .fixture_camera import reconstruct as fuse
    from .fixture_trials import compile_scene,score
    from .revision import publish,encode
    from .state_throw_in import recover as throws
    from .state_spacing import recover as spacing
    from .check_continuous_replay import audit
    from collections import Counter
    guard()
    scene,d,points=scene_inputs(spec,root)
    control=copy.deepcopy(d)
    compile_scene(copy.deepcopy(scene),control)
    print("Radar",score(control["frames"]),flush=True)
    guard()
    rows=camera(spec,root,overlap=overlap)
    if overlap is not None:overlap.pulse(68,"Calibrating the camera and kits")
    scene.ball_registration=points
    stats=fuse(spec["mid"],scene,d,control,rows,points,guard)
    guard()
    changes=Counter()
    throws(d["frames"],rows,d["projection_model"],changes)
    changes.update(spacing(d["frames"]))
    restored=json.loads(encode(d))
    stats["final"]=score(restored["frames"])
    from .fixture_replay import comparison
    stats["common_mask"]=dict(comparison(restored["frames"],control["frames"]))
    stats["supplemental_poses"]=sum(bool(f.get("supplemental_pose")) for f in restored["frames"])
    stats["coverage"]=audit(restored["frames"],control["frames"])
    stats["changes"]=changes
    if "radar_retry" in d:stats["radar_retry"]=d["radar_retry"]
    stats["solver"]=solver_version()
    stats["camera_blocks"]={p.name:digest(p) for p in sorted((root/"measurements").glob("*.json.gz"))}
    d["scouting_provenance"]=dict(solver=stats["solver"],camera_blocks=stats["camera_blocks"],
        capture=json.loads((root/"capture.json").read_bytes()) if (root/"capture.json").exists() else None)
    motion=stats["final"]["motion"]
    if motion["player_jumps"] or motion["ball_jumps"]:
        raise ValueError("unstable motion")
    print("Reconstruction",stats["final"],flush=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        stage=Path(tmp)/"replay"
        stage.mkdir()
        m=publish(stage,d)
        (stage/"evaluation.json").write_bytes(encode(stats))
        target=root/m["revision"]
        if not target.exists():
            stage.rename(target)
        if digest(target/"timeline.json")!=m["revision"]:
            raise ValueError("damaged reconstruction")
        if activate:
            temp=root/"active.partial"
            temp.write_text(m["revision"],encoding="ascii")
            temp.replace(root/"active.txt")
    return target


def run(args,spec,root,*,progress=None,admit=None):
    from .scouting_blind import NoWindows
    def notify(percent=None,message=None):
        guard()
        if progress:progress(percent,message)
    notify(12,"Checking the scoreboard and both halves")
    version_id=capture_version()
    version_file=root/"capture.json"
    if not version_file.exists():
        # Older archives predate the version record. Preserve that distinction.
        legacy=(root/"source.json").exists() or (root/"measurements").exists()
        tmp=root/"capture.partial"
        tmp.write_text(json.dumps(dict(fingerprint=version_id,legacy=legacy)),encoding="utf8")
        tmp.replace(version_file)
    fingerprint=json.loads(version_file.read_bytes())["fingerprint"]
    if (not isinstance(fingerprint,str) or len(fingerprint)!=64 or fingerprint not in
            (version_id,capture_version(legacy_stream=True),capture_version(legacy_hud=True),capture_version(legacy_transfer=True),capture_version(legacy_seek=True))):
        raise ValueError("capture model changed, previous observations retained")
    if not (root/"source.json").exists():
        capture(spec,root)
    load(spec,root)
    if args.reconstruct or args.reports:
        notify(23,"Checking the starting lineup and gaming handles")
        if args.reports and not (root/"lobby.json").exists():
            lobby(args.db,spec,root)
        from .recovery_engine import import_match,activate
        notify(32,"Tracking 22 players and the ball")
        from .scouting_overlap import overlap
        with overlap(args.db,spec,root,notify,enabled=args.reports and getattr(args,"overlap",True)) as stream:
            target=import_match(args.db,spec,root,force=args.reconstruct,commit=not args.reports,overlap=stream)
        if args.reports:
            from .scouting_pipeline import pipeline
            notify(81,"Checking tracking support and continuity")
            if admit:admit(target,spec)
            notify(85,"Updating player evidence and search")
            try:
                pipeline(args.db,[target],notify,expected_revision=target.name)
            except NoWindows:
                notify()
                activate(root,target)
                return "no assessment"
            notify()
            activate(root,target)
    elif args.camera:
        print("Camera observations",len(camera(spec,root)))
    return "complete"


def execute(args,spec,*,progress=None,admit=None):
    """Lock a single registered source for either a desktop or queue request."""
    root=location(args.db,spec)
    root.mkdir(exist_ok=True,parents=True)
    with closing(sqlite3.connect(root/"intake.lock",timeout=0)) as lease:
        lease.execute("BEGIN EXCLUSIVE")
        started=time.monotonic()
        status="interrupted"
        try:
            status=run(args,spec,root,progress=progress,admit=admit)
        except Exception as exc:
            status=type(exc).__name__
            raise
        finally:
            import sys
            torch=sys.modules.get("torch")
            peak=torch.cuda.max_memory_reserved() if torch and torch.cuda.is_initialized() else None
            with (root/"attempts.jsonl").open("a",encoding="utf8") as file:
                print(json.dumps(dict(status=status,seconds=round(time.monotonic()-started,2),
                    ended=time.time(),peak_reserved_bytes=peak)),file=file)
        print(root,flush=True)
        return status


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("fixture",type=int)
    parser.add_argument("vod",nargs="?",default="auto")
    parser.add_argument("start",nargs="?",default="auto")
    parser.add_argument("duration",nargs="?",default="auto")
    parser.add_argument("tags",nargs="*")
    parser.add_argument("--db",type=Path,default=DB)
    parser.add_argument("--camera",action="store_true")
    parser.add_argument("--reconstruct",action="store_true")
    parser.add_argument("--reports",action="store_true")
    args=parser.parse_args()
    from .scouting_sources import resolve
    if (args.reports and not args.reconstruct and args.vod==args.start==args.duration=="auto"
            and not args.tags):
        from .scouting_dispatch import request
        if request(args.db,args.fixture)=="no assessment":
            raise SystemExit(3)
        return
    if (args.start=="auto")!=(args.duration=="auto"):raise ValueError("specify both times")
    window=None if args.start=="auto" else (int(args.start),int(args.duration))
    args.vod,args.start,args.duration,args.tags=resolve(args.db,args.fixture,args.tags,
            None if args.vod=="auto" else args.vod,window)
    spec=register(args.db,args.fixture,args.vod,int(args.start),int(args.duration),args.tags)
    if execute(args,spec)=="no assessment":
        raise SystemExit(3)


if __name__=="__main__":
    from .scouting_sources import NotPublic,SourceRequired,TagsRequired
    try:main()
    except InterruptedError:raise SystemExit(75)
    except NotPublic:raise SystemExit(6)
    except SourceRequired:raise SystemExit(7)
    except TagsRequired:raise SystemExit(8)
    except ValueError as exc:
        print(str(exc))
        raise SystemExit(4)
    except OSError as exc:
        print(type(exc).__name__)
        raise SystemExit(5)
