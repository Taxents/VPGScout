"""Production second pass over one immutable primary reconstruction."""
from collections import Counter
import copy
import json
from .recovery_benchmark import paired,classify
from .scout_evidence import goal_aftermath
from .scouting_actions import decode
from .recovery_radar import tracks
from .solo_radar import build


def reconstruct(data,records,rows,heartbeat,*,signals=None,original=None,peer=None,changes=None,
                field=None,mask=None,screen=None,source_edges=None,clock=None):
    from .pitch_first import Scene
    from .field_registration import DEFAULT
    from .fixture_camera import reconstruct as fuse
    from .fixture_trials import compile_scene,score
    from .state_throw_in import recover as throws
    from .state_spacing import recover as spacing
    from .check_continuous_replay import audit
    from .revision import encode
    live=[f["live"] for f in data["frames"]]
    from .recovery_geometry import original_lines,sensor_cuts
    cuts,continuity=sensor_cuts(data,field,source_edges)
    if field:field=dict(field,primary_lines=original_lines(data["frames"]))
    from .source_alignment import corrected
    from .recovery_appearance import apply
    rows=apply(corrected(rows,signals),signals)
    if mask is not None:
        live,cuts=mask
        if len(live)!=len(data["frames"]):raise ValueError("unbound original live mask")
        restored=[]
    else:
        from .recovery_gameplay import recover as gametime
        if clock is None:clock=data.get("source_screen",{}).get("coverage",{}).get("clock_timeline")
        live,cuts,restored=gametime(live,cuts,rows,records,field,(signals or {}).get("instruments"),
                                    clock,heartbeat=heartbeat)
    context_peaks=records
    heartbeat()
    if original is not None:
        from .recovery_fusion import combine
        records,diagnostic=combine(original,records,live,cuts)
    if screen:
        from .recovery_screen import mask as suppress_cards
        records,card_stats=suppress_cards(records,screen["banners"])
    result=build(records,live,cuts,selection=tracks)
    if not result:raise ValueError("insufficient two-sided HUD")
    radar=[[[p[:3] for p in side if p[3]>0] for side in f] for f in result["frames"]]
    scene=Scene(radar,[[[],[]] for _ in live],[None]*len(live),result["ball"],live,cuts,dict(DEFAULT),
                peer={},stops=set(),flight=set(),contacts=set())
    d={k:data[k] for k in ("schema","id","vod","start","fps","title","roles","anonymous","queue",
                            "analysis_eligible","episodes","source_screen") if k in data}
    d["title"]=d["title"].removesuffix(" · Pitch first · Game state")
    d.update(sensor_mode="radar",frames=[dict(live=ok,cut=i in cuts,control="unknown",
                                                team=[],other=[],ball=None) for i,ok in enumerate(live)])
    control=copy.deepcopy(d)
    compile_scene(copy.deepcopy(scene),control)
    print("Radar",score(control["frames"]),flush=True)
    heartbeat()
    scene.ball_registration=records
    from .recovery_overlay import remove
    rows,overlay=remove(rows,live)
    if signals:
        scene.pitch_cues=signals["pitch"]
    scene.field_evidence=field
    from .recovery_phases import corners,setup_positions,annotate,breakdown,prompt_corners
    scene.stationary_kicks=corners(scene.radar,live,(signals or {}).get("pitch",{}),data["frames"],cuts)
    if signals:
        extra=prompt_corners(signals.get("instruments"),signals.get("flags",{}),signals["pitch"],
                             data["frames"],live)
        scene.stationary_kicks.update(extra)
    if changes is None:changes=d.get("source_screen",{}).get("coverage",{}).get("score_changes",())
    stats=fuse(d["id"],scene,d,control,rows,records,heartbeat,peer=peer,changes=changes)
    score_changes=changes
    stats["overlay"]=overlay
    stats["primary_lines"]=len((field or {}).get("primary_lines",{}))
    stats["continuous_camera"]=continuity
    stats["recovered_play"]=restored
    if restored:d["recovered_play"]=restored
    if screen:stats["score_cards"]=card_stats
    if original is not None:stats["fusion"]=diagnostic
    heartbeat()
    changes=Counter()
    throws(d["frames"],rows,d["projection_model"],changes)
    changes.update(spacing(d["frames"]))
    d=json.loads(encode(d))
    from .recovery_routes import recover as routes
    setups=setup_positions(d["frames"],data["frames"],scene.stationary_kicks)
    stats["routes"]=routes(d,data,rows,setups)
    stats["phases"]=annotate(d,score_changes,setups,(signals or {}).get("instruments"))
    from .recovery_air import recover as flights
    stats["air_review"]=flights(d["frames"],rows,d["projection_model"])
    from .recovery_penalty import recover as penalties
    from .recovery_rebound import recover as rebounds
    from .recovery_clearance import recover as clearances
    stats["penalties"]=penalties(d["frames"],(signals or {}).get("instruments"))
    d["phases"]["counts"]=dict(Counter(f.get("review_phase","open") for f in d["frames"] if f["live"]))
    stats["rebounds"]=rebounds(d["frames"],rows,d["projection_model"],(signals or {}).get("focus",[]),records)
    heartbeat()
    stats["clearances"]=clearances(d["frames"],rows,d["projection_model"])
    from .recovery_team import recover as team
    heartbeat()
    stats["team_review"]=team(d["frames"],rows,d["projection_model"],stats["sensors"]["kit"],records)
    from .recovery_challenge import recover as challenge
    stats["challenges"]=challenge(d["frames"],rows,d["projection_model"])
    from .recovery_restart import recover as restart
    stats["placements"]=restart(d["frames"],rows,d["projection_model"],field,scene.stationary_kicks,
                                (signals or {}).get("instruments"),score_changes,(records,context_peaks),
                                spot=(signals or {}).get("spot"),clock=clock)
    from .recovery_finishes import recover as finishes
    stats["finishes"]=finishes(d,rows,context_peaks,score_changes)
    from .recovery_estimate import recover as estimate
    stats["context"]=estimate(d["frames"],d["id"])
    d["phases"]["counts"]=dict(Counter(f.get("review_phase","open") for f in d["frames"] if f["live"]))
    stats["phases"]=d["phases"]
    d=json.loads(encode(d))
    stats["profile"]=breakdown(d["frames"])
    stats["final"]=score(d["frames"])
    stats["coverage"]=audit(d["frames"],control["frames"])
    stats["changes"]=changes
    stats["paired"]=paired(data,d,changes=True)
    stats["gaps"]=classify(d["frames"])
    stats["actions"]=decode(d["frames"],goal_aftermath(d["frames"]))["outcomes"]
    return d,stats


