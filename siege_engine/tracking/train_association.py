"""Train only on the fixed development recordings. All other VODs are held out."""
import argparse
import json
from pathlib import Path
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from .association import MODEL, FEATURE_VERSION, features, probability
from .timeline import Timeline, LIVE, CUT
from .ball import candidates, N_IMAGE, N_RADAR
from siege_engine.vision.observations import Observations

DEVELOPMENT = {"2952239231", "2954983539", "2953157619", "2948254024", "2952207287"}


def unpack(classifier, depth):
    feature = np.zeros((len(classifier._predictors),2**depth-1),np.int32)
    threshold = np.zeros(feature.shape,np.float32)
    values = np.zeros((len(feature),2**depth),np.float32)
    for i, (tree,) in enumerate(classifier._predictors):
        def walk(node, index, level):
            v = tree.nodes[node]
            if level == depth:
                if not v["is_leaf"]:
                    raise ValueError("Unexpected tree depth")
                values[i,index-feature.shape[1]] = v["value"]
                return
            if not v["is_leaf"]:
                feature[i,index] = v["feature_idx"]
                threshold[i,index] = v["num_threshold"]
            walk(node if v["is_leaf"] else int(v["left"]), index*2+1,level+1)
            walk(node if v["is_leaf"] else int(v["right"]), index*2+2,level+1)
        walk(0,0,0)
    return float(classifier._baseline_prediction[0,0]),feature,threshold,values


def variants(root, path, reference, development, poses=None):
    """Cover both the classic and temporal HUD readers without splitting a VOD.

    The dual-ROI presentation examples exercise missing poses, scarce radar,
    dark ball and partial 30 Hz support. Only development videos contribute
    training rows. No old track positions or identities enter the features.
    """
    from .repair import temporal
    from .geometry import register
    from .solver import _clock

    primary = root / "dark-measurements" / path.name
    obs = Observations.load(primary if primary.is_file() else root / "measurements" / path.name)
    if (str(obs.meta["vod"]) != reference.meta["vod"]
            or obs.meta["start_us"] != reference.meta["start_us"]
            or not np.array_equal(obs.live, reference.live)):
        raise ValueError("Unbound archived measurements")
    yield "classic", obs, reference
    with np.load(root / "aux" / path.name, allow_pickle=False) as archive:
        yield "temporal", temporal(obs, archive["recovery"]), reference
    fresh = root / "full03" / path.name
    if development and fresh.is_file():
        obs = Observations.load(fresh)
        if (str(obs.meta.get("vod")) != reference.meta["vod"]
                or obs.meta["start_us"] != reference.meta["start_us"]
                or len(obs.live) != len(reference.pts)):
            raise ValueError("Unbound presentation measurements")
        pts, bad = _clock(obs)
        track = Timeline.empty(obs.meta["match_id"], pts, obs.meta["timebase"],
                               origin_pts=obs.meta["origin_pts"])
        track.flags[obs.live & ~bad] |= LIVE
        track.flags[obs.cut] |= CUT
        if poses is None:
            register(track, obs)
        else:
            # Reproduce a calibration after the geometry solver has changed.
            # Import only the registered camera. No player, ball, action,
            # height or source field from the saved solve enters a feature.
            frozen = Timeline.load(poses / path.name)
            if (frozen.meta["match_id"] != obs.meta["match_id"]
                    or frozen.meta["vod"] != obs.meta["vod"]
                    or frozen.meta["start_us"] != obs.meta["start_us"]
                    or frozen.meta["timebase"] != obs.meta["timebase"]
                    or frozen.meta["origin_pts"] != obs.meta["origin_pts"]
                    or not np.array_equal(frozen.pts, track.pts)
                    or not np.array_equal(frozen.live, track.live)
                    or not np.array_equal(frozen.flags & CUT, track.flags & CUT)):
                raise ValueError("Frozen camera belongs to a different source or clock")
            track.camera[:] = frozen.camera
        yield "presentation", obs, track


def train(root, output, poses=None):
    development, control = [], []
    split = {}
    counts = {}
    seen = set()
    for path in sorted((root / "tracks-ref").glob("*.npz")):
        ref = Timeline.load(path)
        vod = ref.meta["vod"]
        fit = vod in DEVELOPMENT
        if fit:
            seen.add(vod)
        split[path.stem] = "development" if fit else "validation"
        for name, obs, track in variants(root, path, ref, fit, poses):
            c = candidates(obs, track)
            (t, j), x = features(obs, track, c)
            ok = (ref.direct[t, 22] & (ref.disputes[t] == 0) & ~ref.blocked[t]
                  & ((ref.z[t] < .6) | np.isnan(ref.z[t])))
            y = np.linalg.norm(c.xy[t, j] - ref.xy[t, 22], axis=1) < 2.5
            counts[f"{path.stem}/{name}"] = int(ok.sum())
            (development if fit else control).append((x[ok], y[ok], j[ok] >= N_IMAGE))
    if seen != DEVELOPMENT or not control:
        raise ValueError("Missing development or validation recordings")
    x, y = (np.concatenate(part) for part in list(zip(*development))[:2])
    v, w, kinds = (np.concatenate(part) for part in zip(*control))
    depth = 5
    net = HistGradientBoostingClassifier(max_depth=depth, max_iter=54, learning_rate=.13,
            random_state=71, min_samples_leaf=95, l2_regularization=1., early_stopping=False)
    with threadpool_limits(limits=3):
        net.fit(x, y)
        artifact = unpack(net, depth)
        actual = probability(v, artifact)
        reference = net.predict_proba(v)[:, 1]
    error = np.mean(abs(actual - reference))
    if error > .0002:
        raise ValueError(f"Portable model failed parity {error}")
    print("development", len(y), "validation", len(w), "portable MAE", error)
    for name, cols in (("camera", ~kinds), ("radar", kinds)):
        for t in (.5, .7, .8, .9, .95, .98):
            mask = (actual >= t) & cols
            print(name, "threshold", t, "agreement", round(float(w[mask].mean()), 5),
                  "count", int(mask.sum()), "positive recall", round(float(w[mask].sum()/w[cols].sum()), 5))
    baseline, feature, threshold, values = artifact
    result = dict(format=2, objective="local-2.5m", features=FEATURE_VERSION, layout=[N_IMAGE, N_RADAR],
                  label_source="legacy-direct-within-2.5m", split=split, examples=counts,
                  baseline=baseline, feature=feature.tolist(), threshold=threshold.tolist(),
                  values=values.tolist())
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as f:
        json.dump(result, f, separators=(",", ":"), allow_nan=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root",type=Path,required=True)
    cli.add_argument("--output",type=Path,default=MODEL)
    cli.add_argument("--poses", type=Path, help="Reuse camera registrations on the same presentation clock")
    args = cli.parse_args()
    train(args.root, args.output, args.poses)
