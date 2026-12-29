"""Trusted local PIM side of the offline example. Never expose as a service."""

import sys
from hashlib import sha256
from pathlib import Path

from ktb.compat.schema import line, loads


def main():
    from pim import basis

    request = loads(sys.stdin.buffer.read())
    request["path"] = Path(request["path"])
    evidence = [(data.encode("ascii"), pin) for data, pin in request["evidence"]]
    request["evidence"] = evidence
    result = basis.reopen(**request)
    returned = []
    for data, _ in evidence:
        encoded = basis.encode(loads(data))
        returned.append([encoded.decode("ascii"), sha256(encoded).hexdigest()])
    sys.stdout.buffer.write(line(dict(result=result, evidence=returned)))


if __name__ == "__main__":
    main()
