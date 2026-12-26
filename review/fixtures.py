"""Materialize only the pinned public controls, outside the working tree."""

import json
import lzma
import tempfile
from functools import cache
from hashlib import sha256
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
FOLDER = BASE / "fixtures/005"
MANIFEST = "0255b0e9773bc05e6ccead4bcfdac9d128c37b35f50287a87fcc15cac04ec072"
SNAPSHOT = "5a3e6d2b19c2f66dd934b346c109aebb1c5ad42022a16406717e7f94b78ec1ce"


def inventory():
    raw = (FOLDER / "manifest.json").read_bytes()
    if sha256(raw).hexdigest() != MANIFEST:
        raise ValueError("fixture manifest changed")
    return json.loads(raw)


def read(name):
    pin = inventory()[name]
    raw = lzma.decompress((FOLDER / (name + ".xz")).read_bytes())
    if sha256(raw).hexdigest() != pin:
        raise ValueError(f"{name} fixture changed")
    return raw


def extract(folder):
    for name in inventory():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(read(name))


@cache
def temporary():
    tmp = tempfile.TemporaryDirectory()
    extract(Path(tmp.name))
    return tmp


def fixtures():
    return Path(temporary().name)


if __name__ == "__main__":
    import sys

    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=False)
    extract(out)
