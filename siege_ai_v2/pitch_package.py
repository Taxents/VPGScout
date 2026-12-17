"""Store the display timeline beside its own run. No report or profile mutation."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import zlib
from .pitch_inputs import worker_input
from .build_pitch_first import compile_scene
from .revision import encode,publish


def stage(output,data,detail,marks=None,peer=None,peaks=None,*,store=None,progress=lambda:None,secondary=None,dense=False):
    raw=output.read_bytes()
    source=json.loads(raw)
    fixture=data["match_id"]
    vod=data["vod"]
    if (not str(vod).isdigit() or source["source"]["match_id"]!=fixture
            or source["source"]["url"].split("?")[0]!=f"https://www.twitch.tv/videos/{vod}"
            or source["source"]["offset_s"]!=detail["offset"] or source["fps"]!=6
            or len(source["frames"])!=len(detail["live"])):
        raise ValueError("Source binding failed")
    scene,review=worker_input(data,detail,marks,peer,peaks)
    if store is not None:
        import cv2
        try:
            from .pixel_evidence import enrich
            enrich(scene,store,progress)
        except InterruptedError:
            raise
        except (RuntimeError,ValueError,OSError,ImportError,cv2.error) as error:
            scene,review=worker_input(data,detail,marks,peer,peaks)
            scene.pixels={"unavailable":type(error).__name__}
            print("Native replay pass unavailable",str(error)[:160],flush=True)
    other=None
    if secondary:
        from .second_camera import bound
        try:
            progress()
            other=bound(secondary,review,scene.pitch_cues)
            review["peer_vod"]=secondary["vod"]
            review["periods"]=secondary.get("periods",[])
        except (ValueError,KeyError,IndexError,TypeError) as error:
            print("Second camera unavailable",str(error)[:160],flush=True)
    metrics=compile_scene(scene,review,other)
    for k in ("team","other"):
        c=metrics["camera_checks"][k]
        if c.get("checked",0)<100 or c["aligned"]<=2*max(c["early"],c["late"],c["opposite"]):
            raise ValueError("Insufficient camera alignment")
    review["run_crc"]=zlib.crc32(raw)
    root=output.parent/"pitch-first"
    root.mkdir(exist_ok=True)
    if dense and review.get("projection_model") and review.get("continuous"):
        from . import game_state,state_capture
        from .check_continuous_replay import audit
        # A failed second pass must never partially overwrite the original review.
        try:
            with TemporaryDirectory(dir=root) as work:
                state_capture.capture(review,work,progress)
                observations=state_capture.load(review,work)
                candidate=json.loads(encode(review))
                from .state_dual import binding
                alternate=None
                if other is not None and (spec:=binding(candidate,secondary)):
                    try:
                        folder=Path(work)/'opponent'
                        state_capture.capture(spec,folder,progress)
                        alternate=state_capture.load(spec,folder)
                    except InterruptedError:
                        raise
                    except (ValueError,RuntimeError,OSError) as exc:
                        metrics['opponent_dense_failure']=type(exc).__name__
                result=game_state.solve(candidate,observations,secondary if other is not None else None,
                                        progress,scene.pitch_cues,source.get('coverage',{}).get('score_changes',[]),alternate,peaks)
                result["coverage"]=audit(candidate["frames"],review["frames"])
                metrics["game_state"]=result
                review=candidate
        except InterruptedError:
            raise
        except (ValueError,TypeError,KeyError,IndexError,OSError,ArithmeticError,RuntimeError,ImportError,AssertionError) as error:
            metrics["dense_failure"]=type(error).__name__
            print("High-rate pass unavailable",type(error).__name__,flush=True)
    with TemporaryDirectory(dir=root) as tmp:
        folder=Path(tmp)/"ready"
        folder.mkdir()
        manifest=publish(folder,review)
        (folder/"evaluation.json").write_bytes(encode(metrics))
        target=root/manifest["revision"]
        if not target.exists():
            folder.rename(target)
        if (hashlib.sha256((target/"timeline.json").read_bytes()).hexdigest()!=manifest["revision"]
                or json.loads((target/"manifest.json").read_bytes())!=manifest):
            raise ValueError("Cached package damaged")
        if output.read_bytes()!=raw:
            raise ValueError("Run changed during reconstruction")
        pointer=Path(tmp)/"active.json"
        pointer.write_bytes(encode(dict(revision=manifest["revision"],crc=review["run_crc"])))
        pointer.replace(root/"active.json")
    return target
