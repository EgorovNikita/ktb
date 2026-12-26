"""Independent smoke fixture. No acceptance or private judge input reaches codecs."""

import json
import sys
from pathlib import Path

from ktb.runner import digest, snapshot
from ktb.trials import ROUTES, probe

if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True)
    manifest = Path("probe/SHA256SUMS").read_bytes()
    if digest(manifest) != "a708f841b5862d95bbaF90aac1d1e627787a7aab5073531d126b513cfc124e01".lower():
        sys.exit("Unexpected probe manifest")
    for line in manifest.decode().splitlines():
        sha, path = line.split()
        if digest((Path("probe") / path).read_bytes()) != sha:
            sys.exit("Probe input mismatch")
    report = probe(Path("probe"), out)
    report["snapshot"] = snapshot()
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for name, value in report["scores"].items():
        print(name, value["metrics"]["semantic"]["n"], "/ 5", value["metrics"]["proof"]["n"], "/ 4")
    sys.exit(int(any(report["trace"][r]["status"] != "PASS" for r in ROUTES)))
