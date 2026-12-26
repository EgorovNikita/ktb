"""Verify the frozen English tree or its zip, including JSON inside wire records."""

import base64
import hashlib
import io
import json
import sys
import unicodedata
import zipfile
from pathlib import Path


def check_text(name, text):
    if any("CYRILLIC" in unicodedata.name(ch, "") for ch in set(text) if ord(ch) > 127):
        raise ValueError(f"Unexpected script in {name}")


def visit(name, value):
    if isinstance(value, dict):
        for k, v in value.items():
            check_text(name, k)
            if k.endswith("_inputs_b64"):
                for frame in v:
                    scan(name + ".json", base64.b64decode(frame, validate=True))
            else:
                visit(name, v)
    elif isinstance(value, list):
        for v in value:
            visit(name, v)
    elif isinstance(value, str):
        check_text(name, value)
        if value[:1] in ("{", "[") and "\\" in value:
            try:
                inner = json.loads(value)
            except ValueError:
                return
            visit(name, inner)


def scan(name, data):
    check_text("file name", name)
    if zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for path in archive.namelist():
                scan(path, archive.read(path))
        return
    text = data.decode("utf-8")
    check_text(name, text)
    if name.endswith(".json"):
        visit(name, json.loads(text))
    if name.endswith("damaged.omp/memories.jsonl"):
        # The negative control replaces the first opening brace with '!'.
        # Scan the damaged bytes above and decode a repaired in-memory copy.
        if (
            hashlib.sha256(data).hexdigest()
            != "d74b12c2c66fb9034b0f616d1599f0762bb8dc46216d1b788bda4f9cc6c1134b"
        ):
            raise ValueError("Unexpected corruption control")
        text = "{" + text[1:]
    if name.endswith(".jsonl"):
        for line in text.splitlines():
            visit(name, json.loads(line))


def check(files):
    for name, data in files.items():
        scan(name, data)
    manifest = files["SHA256SUMS"].decode().splitlines()
    actual = [
        hashlib.sha256(files[name]).hexdigest() + "  " + name
        for name in sorted(files)
        if name != "SHA256SUMS"
    ]
    if manifest != actual:
        raise ValueError("File inventory or checksum mismatch")
    print("PASS", len(files), "files including manifest")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        with zipfile.ZipFile(sys.argv[1]) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)) or not all(
                n.startswith("knowledge-transfer-benchmark/") for n in names
            ):
                raise ValueError("Archive layout")
            check({n.split("/", 1)[1]: archive.read(n) for n in names})
    elif (Path(__file__).parent / ".git").exists():
        import subprocess
        from review import fixtures
        from review.check_panel import inspect

        root = Path(__file__).resolve().parent
        names = subprocess.check_output(["git","ls-files","-z"],cwd=root).decode().split("\0")[:-1]
        subprocess.run(["git","diff","--exit-code","HEAD","--quiet"],cwd=root,check=True)
        for name in names:
            if name.endswith(".xz"):
                key=name.removeprefix("fixtures/005/").removesuffix(".xz")
                scan(key,fixtures.read(key))
            else:
                scan(name,(root/name).read_bytes())
        for name in ("public-005","audit-005","audit-second-005","audit-third-005"):
            inspect(fixtures.fixtures()/name,expected_mode="public" if name.startswith("public") else "audit")
        print("PASS",len(names),"tracked files and four public controls")
    else:
        root = Path(__file__).parent
        check(
            {
                p.relative_to(root).as_posix(): p.read_bytes()
                for p in root.rglob("*")
                if p.is_file()
                and not set(p.relative_to(root).parts) & {"__pycache__", ".venv", ".ruff_cache", ".git"}
            }
        )
