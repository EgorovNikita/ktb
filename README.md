# Knowledge Transfer Benchmark · 0.7.0

KTB measures whether a reader can recover typed answers **and the evidence behind them** after a history passes through a transport. All shipped examples are synthetic. [KTB-006/1](REPRESENT.md) compares representations separately from the accepted [KTB-005/2 score](GENERALIZE.md).

[KTB-007/1](DIRECT.md) tests direct local reading with one fresh message per request. Read the [paired model results](DIRECT_RESULTS.md). Planning, verification and tests run offline. Only the explicit live command can submit prompts.

[KTB-008/1](NECESSITY.md) checks which single changes force a different action or proof. Generate and verify paired histories offline with a deterministic message-only reader.

[KTB-009/1](SUFFICIENCY.md) measures which facts a receiver needs to answer a family of questions. Compare release evidence, decision memory and exact recovery over 320 synthetic histories.

[KTB-010/1](TRANSFER.md) varies effective dates, registration dates and local access independently. Generate new synthetic chains, compare paid dictionaries and inspect a collision for each loss.

Read the [measured results](RESULTS.md) for the pilot reconciliation, control failures and transfer comparison.

## Reproduce the comparison

Run from the root of a clean Git clone. The tested environment is CPython 3.12.6 x64 and Node 24.15.0. Use a virtual environment outside the checkout. Install dependencies once, then run offline. Use fresh sibling output directories or ignored directories under `runs/`. Keep other output and edits outside the checkout between the two runs so their Git status agrees.

```sh
python -m pip install --only-binary=:all: --require-hashes -r requirements-ktb002.txt
python -m pip install --only-binary=:all: msgpack==1.2.4
npm ci --ignore-scripts --no-audit --no-fund
python -m ktb represent --mode public --seed 416005 --out ../comparison
python -m ktb verify-representation --out ../comparison
python -m ktb represent --mode public --seed 416006 --out ../transfer
python -m ktb verify-representation --out ../transfer
python review/transfer_006.py ../comparison ../transfer
```

Open `summary.md` for selected readings, `metrics.csv` for all profiles, `contrasts.csv` for matched costs and `pairs.csv` for subgroup outcomes. The JSON summary includes the frontiers and the primary run's two diagnostics. Verification regenerates every packet from the same revision and dependencies. Keep both runs separate. Software decoding and symbolic readers supply the observed answers. KTB-006 contains no direct model observations.

## Check the release and baseline

```sh
python check_release.py
python -m unittest -q
python controls/005/KTB_004_review/test_ktb_004_review.py
python controls/005/review/test_ktb_005_review.py
python controls/005/controls/check_scope.py
python controls/005/controls/check_queries.py
python review/verify_witnesses.py
python tests/check_public_witness.py --self-test
python review/fixtures.py ../public-controls
python tests/check_public_witness.py ../public-controls/context-005/public_witness.json
python review/recount_005.py ../public-controls/public-005
python review/check_panel.py ../public-controls/public-005 --mode public
python -m ktb generalize --mode public --seed 416005 --out ../fresh-public
python review/check_panel.py ../fresh-public --current --mode public
python -m ktb generalize --mode audit --seed 261208 --out ../simulation
python review/check_panel.py ../simulation --current --mode audit
```

Use all dependencies for acceptance. Any skipped SDK tests leave that gate open. [Source provenance](PROVENANCE.md) identifies the original release. The Git release checker scans tracked files, verifies decompressed public fixtures, and checks the four archived panels. The immutable archive checker accepts the original release ZIP as its argument. No private data is required. The earlier isolated attempt is consumed. No additional isolated execution is part of this procedure.

## Earlier public commands

```sh
python review/balanced_005.py --seed 416005 --out ../balanced
python -m ktb.mixed --seed 416005 --out ../mixed
python -m ktb verify --suite acceptance --seed 416 --out ../verify
python -m ktb compare --suite acceptance --seed 416 --out ../compare
python run_lumen.py ../lumen
python -m ktb study --suite acceptance --challenge challenge --seed 416 --out ../study
python -m ktb.replay --repeat ../study/report.json --out ../repeat
```

The [mapping](ktb/MAPPING.md) and [study](ktb/STUDY.md) describe the exchange profiles. The strict OMP return manifest still lacks the required file list. Diagnostic recovery alone cannot establish strict interoperability.
