"""Exercise the queued-run adapter on isolated copies, including stale input."""
import json,shutil,tempfile
from pathlib import Path
from .baseline import LAB
from .check_star_identity import page
from .check_peer_motion import load as load_peer
from .pitch_package import stage


def check():
    for name in ("continuity-noir-20261213T113644Z","colour-peak-worker-20261213T121549Z"):
        root=next((LAB/name).glob("auto_*"))
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/"match_analysis.json"
            shutil.copyfile(root/output.name,output)
            d=page(root/"lineup.html")
            detail=json.loads((root/"camera-control.json").read_bytes())
            marks=json.loads((LAB/"star-capture.json").read_bytes())["rows"] if d.get("solo") else None
            before=output.read_bytes()
            peer=peaks=None
            if marks:
                _,peer,_,_,peaks=load_peer()
            saved=LAB/"noir-secondary-camera.json"
            secondary=json.loads(saved.read_bytes()) if marks and saved.exists() else None
            target=stage(output,d,detail,marks,peer,peaks,secondary=secondary)
            assert output.read_bytes()==before
            metrics=json.loads((target/"evaluation.json").read_bytes())
            if secondary:
                assert metrics["dual"]["trusted_ticks"]>0
                assert metrics["dual"]["secondary_camera_players"]>0
                assert metrics["dual"]["peer_ball_ticks"]>0
            print(name,target.name,metrics["after"]["all23"],flush=True)
            index=target.parent/"active.json"
            previous=index.read_bytes()
            try:
                stage(output,dict(d,vod="0"),detail,marks)
            except ValueError:
                pass
            else:
                raise AssertionError("Wrong video accepted")
            assert index.read_bytes()==previous


if __name__=="__main__":
    check()
