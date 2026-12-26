"""A separate plan fixes the dataset. Verification replays the measured calls."""

import json
import os
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .design import dataset
from .execute import measure
from .schema import line, loads, require
from .score import summarize

FILES = {"cases.jsonl", "trials.jsonl", "summary.json", "design.json"}


def _regular(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1)


def _folder(path):
    require(path.is_dir() and not path.is_symlink())
    if hasattr(path, "is_junction"):
        require(not path.is_junction())


def _design(path):
    _regular(path)
    raw = path.read_bytes()
    # Generator seeds can have 256 bits. They never enter a history or query.
    config = json.loads(raw.decode("utf-8"))
    require(raw == line(config))
    return raw, dataset(config)


def _rows(path, items):
    with path.open("xb") as target:
        for item in items:
            target.write(line(item))


def _digest(path):
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def manifest(folder):
    return line({name: _digest(folder / name) for name in FILES})


def _trials(folder):
    with (folder / "trials.jsonl").open("rb") as f:
        for raw in f:
            entry = loads(raw)
            require(line(entry) == raw)
            yield entry


def run(plan_path: Path, folder: Path):
    original, cases = _design(plan_path)
    _folder(folder.parent)
    require(not os.path.lexists(folder))
    with TemporaryDirectory(dir=folder.parent) as temp:
        stage = Path(temp) / "run"
        stage.mkdir()
        (stage / "design.json").write_bytes(original)
        _rows(stage / "cases.jsonl", cases)
        with closing(measure(cases)) as trials:
            _rows(stage / "trials.jsonl", trials)
        result = summarize(cases, _trials(stage))
        (stage / "summary.json").write_bytes(line(result))
        require(plan_path.read_bytes() == original and not os.path.lexists(folder))
        (stage / "manifest.json").write_bytes(manifest(stage))
        stage.rename(folder)
    return result


def _compare(folder, name, items):
    with (folder / name).open("rb") as f:
        for item in items:
            if f.readline() != line(item):
                raise ValueError(f"changed {name}")
        if f.read(1):
            raise ValueError(f"extra rows in {name}")


def verify(plan_path: Path, folder: Path):
    _folder(folder)
    require(not plan_path.resolve().is_relative_to(folder.resolve()))
    original, cases = _design(plan_path)
    require({f.name for f in folder.iterdir()} == FILES | {"manifest.json"})
    for member in folder.iterdir():
        _regular(member)
    initial = manifest(folder)
    require((folder / "manifest.json").read_bytes() == initial)
    require((folder / "design.json").read_bytes() == original)
    _compare(folder, "cases.jsonl", cases)
    with closing(measure(cases)) as trials:
        _compare(folder, "trials.jsonl", trials)
    result = summarize(cases, _trials(folder))
    _compare(folder, "summary.json", [result])
    require(manifest(folder) == initial == (folder / "manifest.json").read_bytes())
    require(plan_path.read_bytes() == original)
    return result
