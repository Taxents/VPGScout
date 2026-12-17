"""Pin the pre-upgrade worker and its model files with the old native client.

The old app finds its worker by walking up from the executable. Restore its
original directory layout or it could use Python modules from an upgraded app.
The archive intentionally contains no library data. The live fork supplies it.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath
import os
import tempfile
import zipfile


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def included(key):
    path = PurePosixPath(key)
    parts = path.parts
    if (path.is_absolute() or path.as_posix() != key or ".." in parts or "\\" in key
            or ":" in key or not parts or any(x.endswith((".", " ")) for x in parts)):
        raise ValueError("Invalid archive entry")
    return (parts[0] == "siege_ai_v2" and path.suffix in
            (".py", ".pt", ".js", ".html", ".json", ".sql", ".css", ".npy", ".npz")
            or parts[0] in ("fc27_cv_analytics", "tools") and path.suffix == ".py"
            or key.startswith(("siege-studio/models/", "siege-studio/dist/models/"))
            and path.suffix in (".dll", ".onnx", ".json")
            or key in ("siege-studio/dist/onnxruntime.dll",
                       "siege-studio/dist/onnxruntime_providers_shared.dll"))


def verify(archive, reference, destination=None):
    """Check all checksums before allowing the fallback executable to be exposed."""
    label = reference["name"]
    path = archive / label
    if path.name != label or not label.endswith(".zip") or path.resolve(strict=True) != path.absolute():
        raise ValueError("Unsafe worker archive")
    if sha(path) != reference["sha256"]:
        raise ValueError("Pinned worker checksum mismatch")
    with zipfile.ZipFile(path, "r") as bundle:
        receipts = json.loads(bundle.read("files.json"))
        entries = bundle.infolist()
        if (len(entries) != len(receipts) + 1 or len(receipts) != reference["files"]
                or {r.filename for r in entries} != set(receipts) | {"files.json"}
                or "siege_ai_v2/auto_queue.py" not in receipts or "siege_ai_v2/config.py" not in receipts):
            raise ValueError("Incomplete legacy worker")
        for key, proof in receipts.items():
            if not included(key) or not 0 <= proof["bytes"] <= 256 * 1024**2:
                raise ValueError("Invalid worker archive entry")
            if bundle.getinfo(key).file_size != proof["bytes"]:
                raise ValueError("Invalid worker file length")
            data = bundle.read(key)
            if hashlib.sha256(data).hexdigest() != proof["sha256"]:
                raise ValueError("Damaged worker archive entry")
            if destination is not None:
                target = destination / key
                if target.resolve() != target.absolute() or not target.resolve().is_relative_to(destination.resolve()):
                    raise ValueError("Invalid worker restore path")
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as file:
                    file.write(data)
                if sha(target) != proof["sha256"]:
                    raise ValueError("Worker file failed after restore")
    return len(receipts)


def pin(app, archive, binary_sha):
    archive = archive.resolve()
    archive.mkdir(exist_ok=True, parents=True)
    for manifest in sorted((app/"backups").glob("*/manifest.json")):
        files = json.loads(manifest.read_bytes()).get("files", {})
        if not isinstance(files, dict) or files.get("siege-studio/dist/siege-studio.exe", {}).get("sha256") != binary_sha:
            continue
        tree = manifest.parent / "snapshot"
        inventory = {key:entry for key,entry in files.items() if included(key)}
        meta = json.dumps(inventory, sort_keys=True, separators=(",",":")).encode()
        key = hashlib.sha256(meta).hexdigest()
        target = archive / ("worker-" + key + ".zip")
        if not target.is_file():
            with tempfile.TemporaryDirectory(dir=archive, prefix="pin-") as work:
                tmp = Path(work)/target.name
                with zipfile.ZipFile(tmp,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=2) as bundle:
                    for name, proof in inventory.items():
                        src = tree / name
                        if src.resolve(strict=True) != src.absolute() or sha(src) != proof["sha256"]:
                            raise ValueError("Original source does not match the preservation manifest")
                        bundle.write(src, name)
                    bundle.writestr("files.json", meta)
                if not target.exists():
                    os.rename(tmp,target)
        ref = dict(files=len(inventory), name=target.name, sha256=sha(target))
        with zipfile.ZipFile(target) as bundle:
            if bundle.read("files.json") != meta:
                raise ValueError("Worker inventory changed")
        verify(archive,ref)
        return ref
    raise FileNotFoundError("The original Studio worker snapshot for this client is missing")
