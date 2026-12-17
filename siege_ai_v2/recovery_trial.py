"""Paired development reconstruction from an extra numerical HUD pass."""
import argparse
from .recovery_solver import reconstruct
import json
from pathlib import Path
import numpy as np
from .recovery_benchmark import sources,read,LAB
from .scouting_refresh import digest
from .scouting_contacts import measurement_folder
from .state_capture import load
from .scouting_name_scan import guard


def peaks(path,d,model):
    with np.load(path,allow_pickle=False) as raw:
        if ((str(raw["vod"]),int(raw["start"]),int(raw["hz"]),int(raw["left"]),str(raw["weights"]))
                !=(d["vod"],d["start"],d["fps"],528,digest(model))):
            raise ValueError("unbound HUD pass")
        offsets=raw["offsets"]
        a=raw["points"]
        if (len(offsets)!=len(d["frames"])//6*6+1 or offsets[0]!=0 or offsets[-1]!=len(a)
                or a.dtype!=np.uint8 or a.shape[1:]!=(13,) or np.any(np.diff(offsets)<0)
                or np.any(np.diff(offsets)>56)):
            raise ValueError("invalid HUD measurements")
        rows=np.split(a,offsets[1:-1])
        if any(f["live"] for f in d["frames"][len(rows):]):
            raise ValueError("unscanned active samples")
        return rows+[a[:0]]*(len(d["frames"])-len(rows))


def trial_peer(data):
    """Rebind the original paired trial to the two independent source clocks."""
    from .scouting_audit import TRIALS
    from .state_dual import binding
    if not data.get("peer_vod"):return None,None
    base=TRIALS.parent
    pair=json.loads((base/"pair-review.json").read_bytes())
    second=json.loads((base/"noir-secondary-camera.json").read_bytes())
    if (pair["mid"],[v["vod"] for v in pair["views"]])!=(data["id"],[data["vod"],data["peer_vod"]]):
        raise ValueError("different trials")
    second.update(periods=pair["periods"],shift=pair["windows"][0]["shift"])
    spec=binding(data,second)
    if not spec:raise ValueError("secondary time or position uncertain")
    alt=load(spec,base/"state-lab-20261213"/"opponent-30")
    changes=None
    for path in (base/"continuity-noir-20261213T113644Z").glob("auto_*/match_analysis.json"):
        r=json.loads(path.read_bytes())
        v=r["source"]
        if (v["match_id"],v["url"].split("?")[0],v["offset_s"])==(
              data["id"],"https://www.twitch.tv/videos/"+data["vod"],data["start"]):
            changes=r["coverage"]["score_changes"]
    if changes is None:raise ValueError("missing scoreboard")
    return (second,alt),changes


def input_mask(data,source):
    if "source_screen" in data:
        from .scouting_intake import load as archive
        return archive(data["source_screen"],source.parent)[1:3]
    from .fixture_trials import inputs
    scene,meta=inputs(source.name)
    if any(meta[k]!=data[k] for k in ("id","vod","start","fps")):
        raise ValueError("control does not describe this VOD")
    return scene.live,scene.cuts


def main(mid,name,dest,combined=False,raw_mask=False):
    from .revision import publish,encode
    guard()
    source=next(p for p in sources() if json.loads((p/"manifest.json").read_bytes())["fixture"]==mid)
    data,rev=read(source)
    raw=LAB/(name+".npz")
    weights=LAB/("triangles.pt" if name in ("mindset","noir") else "discs.pt")
    records=peaks(raw,data,weights)
    rows=load(data,measurement_folder(source))
    from .recovery_signals import load as latest
    from .scouting_audit import DB
    signals=latest(DB,data)
    original=None
    if combined:
        if "source_screen" in data:
            from .scouting_intake import load as archive
            original=archive(data["source_screen"],source.parent)[3]
        else:
            from .radar_recovery import load as archive
            original=archive(data)
    peer,changes=trial_peer(data) if combined else (None,None)
    mask=input_mask(data,source) if raw_mask else None
    if not peer and "source_screen" not in data:
        from .scouting_audit import TRIALS,reader
        from contextlib import closing
        from .scout_evidence import validate_cues
        path={"mindset":"holdout-1654168.json","villarreal":"disc-holdout.json"}.get(source.name)
        if path:
            packet=json.loads((TRIALS.parent/path).read_bytes())
            with closing(reader(DB)) as db:
                match=db.execute("SELECT * FROM fixtures WHERE match_id=?",(data["id"],)).fetchone()
            validate_cues(packet,data,match)
            changes=packet["coverage"]["score_changes"]
    from .recovery_field import load as latest_field
    field=latest_field(DB,data)
    from .recovery_screen import load as latest_screen
    screen=latest_screen(DB,data)
    d,stats=reconstruct(data,records,rows,guard,signals=signals,original=original,peer=peer,changes=changes,
                        field=field,mask=mask,screen=screen,source_edges=input_mask(data,source)[1])
    print(stats["paired"],stats["actions"],stats["final"],flush=True)
    dest.mkdir(parents=True,exist_ok=False)
    d["recovery_trial"]=dict(baseline=rev,extra=digest(raw),weights=digest(weights),
                              signals=signals["checksum"] if signals else None,
                              field=field["checksum"] if field else None,combined=combined,raw_mask=raw_mask,
                              screen=screen["checksum"] if screen else None)
    publish(dest,d)
    (dest/"evaluation.json").write_bytes(encode(stats))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("fixture",type=int)
    parser.add_argument("name")
    parser.add_argument("dest",type=Path)
    parser.add_argument("--combined",action="store_true")
    parser.add_argument("--raw-mask",action="store_true")
    args=parser.parse_args()
    main(args.fixture,args.name,args.dest,args.combined,args.raw_mask)
