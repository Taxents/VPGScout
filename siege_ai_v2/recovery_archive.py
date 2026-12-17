"""Migrate the three original project fixtures without modifying their source files."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import shutil
import tempfile

from .recovery_benchmark import LAB,read
from .recovery_engine import activate,build,current,evidence
from .recovery_trial import trial_peer,peaks,input_mask
from .scouting_audit import DB,TRIALS,reader
from .scouting_contacts import measurement_files
from .scouting_lobby import sources as lobbies
from .scouting_name_scan import guard
from .scouting_refresh import digest
from .scout_evidence import validate_cues


ARCHIVES={"mindset":("triangles","holdout-1654168.json"),
          "noir":("triangles",None),
          "villarreal":("discs","disc-holdout.json")}


def copy_once(path,destination):
    destination.parent.mkdir(exist_ok=True,parents=True)
    if not destination.is_file():
        with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
            stage=Path(tmp)/path.name
            shutil.copyfile(path,stage)
            if digest(stage)!=digest(path):raise ValueError("archive changed during migration")
            stage.rename(destination)
    if digest(path)!=digest(destination):raise ValueError("archive already contains a different file")


def scorecard(db,data,file):
    base=TRIALS.parent
    with closing(reader(db)) as c:
        fixture=c.execute("SELECT * FROM fixtures WHERE match_id=?",(data["id"],)).fetchone()
    if file:packet=json.loads((base/file).read_bytes())
    else:
        matches=[]
        for path in (base/"continuity-noir-20261213T113644Z").glob("auto_*/match_analysis.json"):
            x=json.loads(path.read_bytes())
            source=x["source"]
            if (source["match_id"],source["url"].split("?")[0],source["offset_s"])==(
                    data["id"],"https://www.twitch.tv/videos/"+data["vod"],data["start"]):
                matches.append(x["coverage"])
        if len(matches)!=1:raise ValueError("missing or ambiguous scoreboard")
        packet=dict(mid=data["id"],vod=data["vod"],start=data["start"],frames=len(data["frames"]),
            teams=[fixture["home_team"],fixture["away_team"]],
            expected=[fixture["home_score"],fixture["away_score"]],coverage=matches[0])
    validate_cues(packet,data,fixture)
    coverage={k:packet["coverage"][k] for k in ("clock_complete","last_score","score_changes",
                                              "clock_timeline","scoreboard")}
    return dict({k:packet[k] for k in ("mid","vod","start","frames","teams","expected")},coverage=coverage)


def migrate(db,name,commit=False,force=False):
    from .radar_recovery import load as original
    from .scouting_intake import solver_version
    guard()
    layout,file=ARCHIVES[name]
    primary=TRIALS/name
    data,base=read(primary)
    root=db.parent/"scouting-reconstructions"/str(data["id"])
    weights=Path(__file__).with_name("models")/f"recovery-{layout}-v1.pt"
    # Reuse the radar from the same clock-aligned pass as the body cues.
    # The original trials used detached lab detections for this step.
    from .recovery_signals import active as selected
    available=selected(db,data)
    detached=None if available and available[1]["spec"]["weights"] else peaks(LAB/(name+".npz"),data,weights)
    signals,screen,geometry=evidence(db,primary,data,weights,online=False,aux=detached)
    records=signals["radar"] if detached is None else detached
    # The paired archive has a partial non-gameplay second after the last
    # whole second on the video reader's clock. Never synthesize live HUD data.
    remainder=len(data["frames"])-len(records)
    if remainder:
        if (not records or not 0<remainder<6 or len(records)%6 or
                any(f["live"] for f in data["frames"][len(records):])):
            raise ValueError("the HUD pass missed gameplay")
        records=records+[records[-1][:0]]*remainder
    card=scorecard(db,data,file)
    for p in measurement_files(primary,data):
        copy_once(p,root/"measurements"/p.name)
    for p in lobbies(data,primary.parent.parent):
        copy_once(p,root.parent/p.name)
    card_raw=json.dumps(card,separators=(",",":"),sort_keys=True).encode()
    dest=root/"scoreboard.json"
    if dest.exists() and dest.read_bytes()!=card_raw:
        # Version one kept only the changes of score. Add the source clock
        # if and only if every previously recorded value is identical.
        previous_card=json.loads(dest.read_bytes())
        subset=dict(card,coverage={k:card["coverage"][k] for k in
                                    ("clock_complete","last_score","score_changes")})
        if previous_card!=subset:raise ValueError("scoreboard changed")
    if not dest.exists() or dest.read_bytes()!=card_raw:
        temp=root/"scoreboard.partial"
        temp.write_bytes(card_raw)
        temp.replace(dest)
    existing=current(root)
    if existing and not force:
        old,_=read(existing)
        prior=old["scouting_provenance"]
        if all(prior[k]==v for k,v in (("primary",base),("solver",solver_version()),
                ("signals",signals["checksum"]),("screen",screen["checksum"]),
                ("instruments",signals["instruments"]["checksum"]),
                ("flags",signals["flag_checksum"]),
                ("field",geometry["checksum"]),("weights",digest(weights)))):
            return existing
    peer,changes=trial_peer(data)
    if changes is not None and changes!=card["coverage"]["score_changes"]:
        raise ValueError("secondary scoreboard mismatch")
    target,stats=build(primary,root,data,base,records,signals,screen,geometry,original(data),
        weights=weights,peer=peer,changes=card["coverage"]["score_changes"],
        source_edges=input_mask(data,primary)[1],clock=card["coverage"]["clock_timeline"])
    if stats["decision"]!="accepted":raise ValueError("reconstruction held for review")
    if commit:activate(root,target)
    return target


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",type=Path,default=DB)
    parser.add_argument("--commit",action="store_true")
    parser.add_argument("--force",action="store_true")
    parser.add_argument("names",nargs="*")
    args=parser.parse_args()
    for name in args.names or ARCHIVES:
        if name not in ARCHIVES:parser.error("unknown trial")
        print(migrate(args.db,name,commit=args.commit,force=args.force),flush=True)
