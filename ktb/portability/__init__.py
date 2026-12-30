"""Canonical Task Memory subset. Use only in a stable private directory."""
import argparse
import os
import stat
from pathlib import Path
from tempfile import TemporaryDirectory

from ktb.basis import identity
from ktb.compat.schema import line, loads


def encode(history):
    body = dict(history=history, sha256=identity(history))
    return line(dict(version="0.1", selection="history", requires=[], tombstones=[],
                     records=[], extensions={"task.history.v1": body}))


def decode(raw, pin):
    """Only accept the canonical ASCII subset with one LF and an independent pin."""
    try:
        history = loads(raw)["extensions"]["task.history.v1"]["history"]
        if type(raw) is bytes and type(pin) is str and identity(history) == pin and encode(history) == raw:
            return history
    except (ValueError, KeyError, TypeError, RecursionError):
        pass
    raise ValueError("invalid carrier")


def receive(path, pin):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("invalid publication")
    return decode(path.read_bytes(), pin)


def publish(history, path):
    pin = identity(history)
    with TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp) / "stage"
        stage.write_bytes(encode(history))
        receive(stage, pin)
        os.link(stage, path)
    return pin


def exchange(history):
    """Compare every record at every hop before any selection or summarization."""
    from pim import task

    frozen = line(history)
    pin = identity(history)
    with TemporaryDirectory() as work:
        for i, route in enumerate(((publish, task.export, publish), (task.export, publish, task.export))):
            current = loads(frozen)
            for j, send in enumerate(route):
                path = Path(work) / f"hop-{i}-{j}"
                if send(current, path) != pin or path.read_bytes() != encode(history):
                    raise ValueError("encoding changed")
                read = receive if send is task.export else task.receive
                current = read(path, pin)
                if line(current) != frozen:
                    raise ValueError("history changed")


def example():
    from ktb.cut_reader import example as sample

    rows, _ = sample()
    proposal = dict(rows[0], rev=3, stage="proposed", owner=None, source="rain")
    return dict(profile="taskstate/1.1.0", scope=dict(space="lab", project="demo", task="ship"),
                records=[rows[1], proposal, rows[0], rows[1].copy()])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pim", action="store_true")
    args = parser.parse_args()
    history = example()
    pin = identity(history)
    with TemporaryDirectory() as work:
        path = Path(work) / "history"
        publish(history, path)
        if line(receive(path, pin)) != line(history):
            raise ValueError("changed records")
    if args.pim:
        exchange(history)
        print("Both directions agree at each hop")
    try:
        decode(encode(dict(history, records=history["records"][1:])), pin)
    except ValueError:
        print("4 records retained, resealed deletion rejected")
    else:
        raise RuntimeError("deletion went undetected")


if __name__ == "__main__":
    main()
