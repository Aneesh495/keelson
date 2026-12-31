#!/usr/bin/env python3
"""Build and independently verify a manifest-bound offline Wren plan source kit."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PATHS = (
    "src/wren/core/dag.wren",
    "src/wren/core/dag_plan_input.wren",
    "src/wren/core/errors.wren",
    "src/wren/core/json.wren",
    "src/wren/core/priority_queue.wren",
    "test/test_dag_plan_cli.py",
    "test/test_dag_plan_detached.py",
    "tools/dag_plan/Makefile",
    "tools/dag_plan/README.md",
    "tools/dag_plan/example.json",
    "tools/dag_plan/host.c",
    "tools/package_dag_plan.py",
)
MANIFEST = "PLAN_MANIFEST.json"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source():
    head = git("rev-parse", "HEAD").decode().strip()
    tree = git("rev-parse", "HEAD^{tree}").decode().strip()
    files = {}
    rows = {}
    for path in PATHS:
        data = git("show", f"HEAD:{path}")
        if (ROOT / path).read_bytes() != data:
            raise ValueError(f"Working source differs from tracked source: {path}")
        blob = git("rev-parse", f"HEAD:{path}").decode().strip()
        calculated = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
        if calculated != blob:
            raise ValueError(f"Git blob mismatch: {path}")
        files[path] = data
        rows[path] = {"bytes": len(data), "sha256": digest(data), "git_blob": blob}
    manifest = {"schema": "keelson.offline-plan-source/1", "source_head": head,
                "source_tree": tree, "files": rows, "scope": "offline-plan-only"}
    files[MANIFEST] = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    return files, manifest


def package(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, files[name])
    return stream.getvalue()


def verify(data, destination=None):
    expected, manifest = source()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if [entry.filename for entry in entries] != sorted(expected):
            raise ValueError("Unexpected, missing or repeated archive member")
        for entry in entries:
            actual = archive.read(entry)
            if actual != expected[entry.filename] or entry.external_attr >> 16 != 0o100644:
                raise ValueError(f"Archive content or mode mismatch: {entry.filename}")
            if destination is not None:
                path = destination / entry.filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(actual)
    return manifest


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--exercise", action="store_true")
    args = parser.parse_args()
    files, _ = source()
    raw = package(files)
    if raw != package(source()[0]):
        raise ValueError("Detached source builds are not reproducible")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(raw)
    with tempfile.TemporaryDirectory(prefix="keelson-plan-detached-") as temp:
        extracted = Path(temp)
        manifest = verify(args.output.read_bytes(), extracted)
        if args.exercise:
            subprocess.run(["make", "-f", "tools/dag_plan/Makefile", "test-plan-kit"],
                           cwd=extracted, check=True)
    print(f"Verified {len(manifest['files'])} tracked files + manifest")
    print(f"Source head {manifest['source_head']}; tree {manifest['source_tree']}")
    print(f"Archive {len(raw)} bytes, SHA256 {digest(raw)}")


if __name__ == "__main__":
    main()
