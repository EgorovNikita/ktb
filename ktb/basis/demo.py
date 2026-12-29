"""Disposable Git example. Only the test is real. Reviews are synthetic."""

import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from ktb.basis import PROFILE, assess, encode, identity
from ktb.compat.schema import line, loads

SCOPE = dict(space="public", project="ktb", task="cut")
CARD = dict(rev=1, goal="validate", owner="lee", stage="approved", source="ticket",
            since=1, seen=1)
HISTORY = dict(profile="taskstate/1.1.0", scope=SCOPE, records=[CARD])
CUT = dict(actor="lee", read=True, act=True, now=4, until=8, as_of=4, known_at=4,
           journal={}, hidden=[])
TRUST = dict(test="runner", review="peer")
INITIAL = """from ktb.cut_reader import example, select
rows, cut = example()
assert select(rows, cut, 'target') == rows[1:]
"""
ADDITION = """cut['hidden'] = ['elm']
assert select(rows, cut, 'target') is None, 'do not fall back after revocation'
"""


def issue(kind, state):
    raw = encode(dict(profile=PROFILE, history=identity(HISTORY), scope=SCOPE, card=CARD,
                      kind=kind, issuer=TRUST[kind], passed=True, at=4, until=8,
                      head=state["head"], tree=state["tree"]))
    return raw, sha256(raw).hexdigest()


def _env():
    # Keep commits local even when invoked from a hook or a configured checkout.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    return dict(env, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                GIT_AUTHOR_NAME="Example", GIT_COMMITTER_NAME="Example",
                GIT_AUTHOR_EMAIL="demo@example.invalid", GIT_COMMITTER_EMAIL="demo@example.invalid",
                GIT_AUTHOR_DATE="2025-01-01T12:00:00Z", GIT_COMMITTER_DATE="2025-01-01T12:00:00Z")


def _git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, env=_env()).strip()


def observe(root):
    """For this quiescent, fresh repo only. Include new, staged and ignored files."""
    head, tree = _git(root, "rev-parse", "HEAD", "HEAD^{tree}").decode().splitlines()
    dirty = _git(root, "status", "--porcelain=v1", "--ignored", "--untracked-files=all")
    return dict(project="ktb", head=head, tree=tree, clean=not dirty)


def check(root, state):
    if not state["clean"] or state != observe(root):
        raise ValueError("unverified checkout")
    subprocess.run([sys.executable, "-I", "-B", "-c",
                    "import sys; sys.path.insert(0, '.'); import probe"], cwd=root, check=True)
    if state != observe(root):
        raise ValueError("checkout changed during test")
    return issue("test", state)


def _peer(path, pin, state, evidence):
    # Local holder IPC only. In deployment pins must come from a trusted channel.
    request = dict(path=str(path), pin=pin, scope=SCOPE, cut=CUT, state=state, trust=TRUST,
                   evidence=[(raw.decode("ascii"), digest) for raw, digest in evidence])
    data = subprocess.check_output([sys.executable, "-B", "-m", "ktb.basis.peer"],
                                   input=line(request))
    reply = loads(data)
    returned = [(raw.encode("ascii"), digest) for raw, digest in reply["evidence"]]
    if returned != evidence:
        raise ValueError("carrier mismatch")
    return reply["result"], returned


def replay(with_pim=False):
    with TemporaryDirectory() as work:
        root = Path(work) / "copy"
        root.mkdir()
        _git(root, "init", "--quiet", "--object-format=sha1", "--template=")
        source = Path(__file__).resolve().parents[1]
        for name in ("__init__.py", "compat/__init__.py", "compat/decision.py",
                     "compat/schema.py", "resume/__init__.py", "resume/engine.py",
                     "continuation/__init__.py", "cut_reader/__init__.py"):
            module = source / name
            target = root / "ktb" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(module.read_bytes())
        probe = root / "probe.py"
        carrier = Path(work) / "history.json"
        pin = identity(HISTORY)
        if with_pim:
            from pim import task
            if task.export(HISTORY, carrier) != pin:
                raise ValueError("history mismatch")

        def report(event, state, evidence):
            if with_pim:
                other, evidence = _peer(carrier, pin, state, evidence)
            view = assess(HISTORY, pin, SCOPE, CUT, state, TRUST, evidence)
            if with_pim and any(other[k] != view[k] for k in ("answer", "step")):
                raise ValueError("reader mismatch")
            return dict(event=event, git=state, pim=with_pim, **view)

        probe.write_bytes(INITIAL.encode())
        _git(root, "add", ".")
        _git(root, "commit", "-qm", "Check the winning revision")
        old = observe(root)
        proofs = [check(root, old), issue("review", old)]
        yield report("tested", old, proofs)

        probe.write_bytes((INITIAL + ADDITION).encode())
        yield report("edited", observe(root), proofs)
        _git(root, "commit", "-qam", "Check denial after source revocation")
        new = observe(root)
        yield report("committed", new, proofs)
        proofs[0] = check(root, new)
        yield report("retested", new, proofs)
        proofs[1] = issue("review", new)
        yield report("synthetic-review", new, proofs)
