# Knowledge Transfer Benchmark · 0.5.1

**KTB-005/2 is a local acceptance candidate.** The two review findings have regression coverage. Local validation passed. Independent review and a fresh Windows AppContainer measurement remain open. No external model, deployment or release is involved.

Start with [results](RESULT.md), [protocol and examples](GENERALIZE.md) and [the Windows closeout](KTB_005_CLOSEOUT.md). [Review notes](REVIEW.md) identify the two changes and their limits. The earlier [mapping](ktb/MAPPING.md) and [study](ktb/STUDY.md) describe the compatible exchange profiles.

## Check the delivered results

Use the unpacked project root, Python 3.11 or later and an environment outside the tree. The recorded Linux run used CPython 3.12.16 and portable-memory 0.5.0. For a cached wheel use `python -m pip install --no-index --find-links ../wheels --only-binary=:all: --no-deps --require-hashes -r requirements-ktb002.txt`. Run offline. The archive excludes the environment and wheel.

```bash
python check_release.py
python -m unittest -q
python controls/005/KTB_004_review/test_ktb_004_review.py
python controls/005/review/test_ktb_005_review.py
python controls/005/controls/check_scope.py
python controls/005/controls/check_queries.py
python review/recount_005.py runs/public-005
python review/check_panel.py runs/public-005
python review/check_panel.py runs/audit-005
python review/check_panel.py runs/audit-second-005
python review/check_panel.py runs/audit-third-005
python review/verify_witnesses.py
```

The public recount uses the standard library and re-derives decisions from accepted records. The aggregate checker validates counts and source pins. The witness replay uses the SDK to reconstruct the seeded local interventions. None requires a private draw. Skipped SDK tests cannot qualify a build.

## Reproduce the local panels

Choose new output directories outside the project. Local seeds and cases are public. The audit schedules include the reserved interactions, so the family names and semantics are known to anyone reading this package.

```bash
python -m ktb generalize --mode public --seed 416005 --out ../fresh/public-005
python review/recount_005.py ../fresh/public-005
python -m ktb generalize --mode audit --seed 261205 --out ../fresh/audit-005
python -m ktb generalize --mode audit --seed 261206 --out ../fresh/audit-second-005
python -m ktb generalize --mode audit --seed 261207 --out ../fresh/audit-third-005
python review/balanced_005.py --seed 416005 --out ../fresh/balanced-005
python -m ktb.mixed --seed 416005 --out ../fresh/mixed-005
```

The five-operation panel and context size ladder are auxiliary public diagnostics. Neither changes the six-policy primary plan. Keep them separate when interpreting results. The fixed public observations are in `runs/public-005/observations.json`. The timing and validation logs are in `runs/checks-005`. Each report includes its actual revision or points to a source digest.

## Earlier contracts

```bash
python tests/check_public_witness.py --self-test
python -m ktb verify --suite acceptance --seed 416 --out ../fresh/verify
python -m ktb compare --suite acceptance --seed 416 --out ../fresh/compare
python run_lumen.py ../fresh/lumen
python -m ktb study --suite acceptance --challenge challenge --seed 416 --out ../fresh/study
python -m ktb context --mode public --study ../fresh/study/report.json --seed 416 --out ../fresh/context
python tests/check_public_witness.py ../fresh/context/public_witness.json
python -m ktb.replay --repeat ../fresh/study/report.json --out ../fresh/repeat
```

The legacy public context run reports isolation as blocked on Linux. Its symbolic results and the strict OMP return-manifest failure are recorded separately. The older `runs/*-004` fixtures and [version 0.5.0 evidence](reference/005-original/README.md) are historical.

## Identity and rollback

`python check_release.py path/to/archive.zip` checks inventory, digests and decoded text. The runtime snapshot covers `ktb/*.py` and `ktb/suite.sha256`. The archive manifest also covers review scripts, tests, reports and documentation. These checks detect drift. Trust in the sender requires a separate channel. Preserve the prior tree and discard this separate copy to roll back.

