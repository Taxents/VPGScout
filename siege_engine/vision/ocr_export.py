"""Export and benchmark a private OCR candidate without replacing installed plans."""
from __future__ import annotations

import argparse
import io
import json
from pathlib import Path
import time

import torch

from .ocr_corpus import sha
from .ocr_gpu import ALPHABET, ResidualReader, read_model


PROFILE = ((1, 3, 32, 192), (64, 3, 32, 192), (64, 3, 32, 192))


def _write(path, blob):
    with path.open("xb") as file:
        file.write(blob)


def _identity(native=None):
    from .trt_runtime import version
    p = torch.cuda.get_device_properties(0)
    return dict(gpu=p.name, sm=p.major * 10 + p.minor, trt=version(native),
                torch=str(torch.__version__), profile=[list(row) for row in PROFILE])


def export(weights, directory, *, onnx_only=False):
    import onnx
    net = read_model(weights, "cpu")
    if not isinstance(net, ResidualReader):
        raise ValueError("This exporter expects the RGB residual OCR model")
    directory = Path(directory)
    directory.mkdir(exist_ok=False, parents=True)
    stream = io.BytesIO()
    torch.onnx.export(net.eval().half(), torch.zeros(PROFILE[0], dtype=torch.float16), stream,
                      input_names=["image"], output_names=["scores"], opset_version=17,
                      dynamic_axes={"image": {0: "batch"}, "scores": {0: "batch"}}, dynamo=False)
    graph = onnx.load_model_from_string(stream.getvalue())
    onnx.checker.check_model(graph)
    graph_path = directory / "ascii37-crnn-v1.onnx"
    _write(graph_path, stream.getvalue())
    report = dict(weights_sha=sha(weights), onnx_sha=sha(graph_path), alphabet=ALPHABET,
                  shape=list(net.shape), steps=net.steps, version=2, release=False)
    if not onnx_only:
        from siege_ai_v2.gpu_bench import guard
        guard()
        import tensorrt as trt
        report.update(device=_identity())
        log = trt.Logger(trt.Logger.WARNING)
        builder = trt.Builder(log)
        network = builder.create_network()
        parser = trt.OnnxParser(network, log)
        if not parser.parse(stream.getvalue()):
            raise RuntimeError([str(parser.get_error(i)) for i in range(parser.num_errors)])
        config = builder.create_builder_config()
        config.set_memory_pool_limit(trt.MemoryPoolType.WORKSPACE, 256 << 20)
        config.builder_optimization_level = 3
        profile = builder.create_optimization_profile()
        profile.set_shape("image", *PROFILE)
        config.add_optimization_profile(profile)
        guard()
        start = time.monotonic()
        result = builder.build_serialized_network(network, config)
        if not result:
            raise RuntimeError("TensorRT OCR build failed")
        guard()
        report["build_seconds"] = time.monotonic() - start
        path = directory / "192x32.engine"
        _write(path, bytes(result))
        report["engine_sha"] = sha(path)
    _write(directory / "manifest.json", json.dumps(report, indent=2, sort_keys=True).encode())
    return report


def load_plan(directory, weights, *, native=None):
    from .trt_runtime import Plan
    directory = Path(directory)
    report = json.loads((directory / "manifest.json").read_bytes())
    path = directory / "192x32.engine"
    if (report.get("device") != _identity(native) or report.get("weights_sha") != sha(weights)
            or report.get("version") != 2 or report.get("shape") != list(ResidualReader.shape)
            or report.get("steps") != ResidualReader.steps or report.get("alphabet") != ALPHABET
            or report.get("onnx_sha") != sha(directory / "ascii37-crnn-v1.onnx")
            or report.get("engine_sha") != sha(path)):
        raise ValueError("OCR plan is unbound or incompatible")
    return Plan(path,native=native)


@torch.inference_mode()
def parity(directory, weights, images):
    """Compare every retained output including partial batches, not just argmax."""
    from .ocr_gpu import greedy
    from siege_ai_v2.gpu_bench import guard
    guard()
    engine = load_plan(directory, weights)
    reference = read_model(weights, "cuda").half()
    errors = changes = 0
    peak = 0.
    for i in range(0, len(images), 64):
        guard()
        x = torch.as_tensor(images[i:i+64], device="cuda").permute(0, 3, 1, 2).contiguous()
        x = ((235 - x.float()) / 120.).half()
        actual, expected = engine(x), reference(x)
        if not torch.isfinite(actual).all() or actual.shape != expected.shape:
            raise ValueError("Invalid OCR engine result")
        residual = (actual.float().softmax(-1) - expected.float().softmax(-1)).abs()
        peak = max(peak, float(residual.max()))
        errors += int((residual.amax((1, 2)) > .02).sum())
        changes += sum(a != b for (a, _), (b, _) in zip(greedy(actual), greedy(expected), strict=True))
    return dict(n=len(images), above_02=errors, max_score_delta=peak, changed_transcripts=changes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--weights", type=Path, required=True)
    cli.add_argument("--directory", type=Path, required=True)
    cli.add_argument("--onnx-only", action="store_true")
    print(json.dumps(export(**vars(cli.parse_args())), indent=2))
