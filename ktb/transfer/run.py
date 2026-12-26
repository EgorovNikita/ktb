"""Persist trusted evidence. Verification recomputes every byte without a source directory."""

from hashlib import sha256
from pathlib import Path

from ktb.direct.score import decode
from ktb.represent.formats import need

from .experiment import dataset, inputs, line, outputs

ROOT = Path(__file__).resolve().parents[2]


def location(folder):
    folder = Path(folder).absolute()
    for path in (folder, *folder.parents):
        need(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
             "linked directory")
    folder = folder.resolve()
    need(not folder.is_relative_to(ROOT), "use an external directory")
    return folder


def check_file(path):
    need(path.is_file() and not path.is_symlink(), "invalid " + path.name)


def file_digest(path, records, writing):
    hasher = sha256()
    if not writing:
        check_file(path)
    with path.open("xb" if writing else "rb") as stream:
        for record in records:
            hasher.update(record)
            if writing:
                stream.write(record)
            else:
                need(stream.read(len(record)) == record, "changed " + path.name)
        if not writing:
            need(not stream.read(1), "changed " + path.name)
    return hasher.hexdigest()


def bundle(folder, config, data, *, result, writing):
    if writing:
        folder.mkdir(mode=0o700, exist_ok=False)
    else:
        check_file(folder / "complete.json")
    hashes = {}
    for name, records in inputs(config, *data):
        hashes[name] = file_digest(folder / name, records, writing)
    if result:
        for name, records in outputs(config, *data):
            hashes[name] = file_digest(folder / name, records, writing)
    inventory = {p.name for p in folder.iterdir()}
    need(inventory == (set(hashes) if writing else {*hashes, "complete.json"}), "file inventory")
    file_digest(folder / "complete.json", [line(hashes)], writing)


def generate(folder, config):
    bundle(location(folder), config, dataset(config), result=False, writing=True)


def execute(source, destination=None):
    """Run into a new sibling or verify an existing, self-contained result."""
    source = location(source)
    if destination is not None:
        destination = location(destination)
        need(not source.is_relative_to(destination) and not destination.is_relative_to(source),
             "overlapping directories")
        need(not destination.exists(), "destination exists")
    path = source / "plan.json"
    check_file(path)
    need(path.stat().st_size <= 1024, "plan too large")
    config = decode(path.read_bytes().decode())
    data = dataset(config)
    bundle(source, config, data, result=destination is None, writing=False)
    if destination is not None:
        bundle(destination, config, data, result=True, writing=True)
