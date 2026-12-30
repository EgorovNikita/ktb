# Knowledge Transfer Benchmark

**Can a system still explain a decision after its history has been compressed, transferred, and read under a different access policy?**

KTB is a collection of reproducible experiments with synthetic histories. A sender encodes a history. A reader receives it and answers questions. The evaluator checks the typed answer, the exact supporting events and sources, and how much information survived the transfer.

[Run an experiment](#reproduce-the-comparison) · [Study a counterexample](SUFFICIENCY.md#distinguishing-examples) · [Inspect the model pilot](DIRECT_RESULTS.md) · [Cite KTB](CITATION.cff)

## How much task history should I send?

[Replay the software grid and recount the model results](RETURN.md).
Try a short card, a brief and full history on the same tasks.

## Does an earlier review still apply?

Run `python -B -m ktb.basis` with Git and Python 3.12. The
[offline example](BASIS.md) changes a test in a disposable copy.
It recovers the same approval, stops on a dirty checkout and requests
a fresh test and review after commit. Reviews are synthetic. Even a
match grants no write permission. PIM is optional.

## Returning after a plan change

[Try a single cut with an offline stub or a local model](CUT_READER.md).

Run `python -B -m ktb.continuation` to see a late withdrawal in a fresh process.
The [sequential protocol](CONTINUATION.md) measures six reads including recovery.

## How much task history should a fresh reader get?

Run with Python 3.12 from a checkout. A late receipt changes the answer
about the same day from **prepare** to **stop**. Try changing the actor.

```sh
python -B -m ktb.resume --trace
python -B -m ktb.resume --known-at 3 --actor jordan
python -B -m ktb.resume.study freeze ../example
python -B -m ktb.resume.study run ../example --seed 1347a201cb4c11bb907053ea5472d116
python -B -m ktb.resume.study verify ../example
python -I -B controls/recount_resume.py ../example
```

With a cold reader and 4096 bytes per question on this **development**
grid, selecting one revision and fetching its evidence answered all 384
questions exactly (64 complete six-answer vectors, 698 bytes on average).
Full history under the same cap answered 232 (24 complete vectors).
Uncapped full history answered all 384 at 5334 bytes on average.
The targeted method needs a trusted selector and a second request for
a visible card. To inspect the entire history, use the full method.

Call `ktb.resume.trial(cards, q, method="target", budget=4096, mode="cold")`
on a single task. Each card has rev, stage, goal, owner, source, since and
seen. Supply as_of, known_at, actor, read, act and a journal mapping goals
to pending or done in q. Use the answer only when missing is empty.
Storage and preparation counters are private evaluator diagnostics.
For the separate linear dependency profile, `ktb.resume.strict.solve` takes
facts and queries as UTF-8 bytes under the [chain rules](COMPATIBILITY.md).

See [the full protocol](RESUME.md) for reproduction, ambiguity bounds,
uncertainty and limits. These synthetic programmatic reads cannot establish
a minimum context size or predict language model behavior.

## A result you can reproduce

A team records an earlier decision in March. Suppose you replace its exact registration date with a single bit saying whether it was recorded by March 10. How much does that cost in accuracy?

- **Ask about March 10 alone.** The bit suffices for decision memory on all 320 histories.
- **Add March 11.** At most 240 of 320 histories can now get both answers right. The bit merges histories that require different answers.
- **Ask for the release decision and its evidence.** All 320 remain answerable in this design, even if the registration date of the first decision is removed.

The [finite experiment](SUFFICIENCY.md#measured-results) counts a history as correct only when its whole answer vector matches. The ceiling follows from groups of identical messages. It applies to this equally weighted design. To see the effect of a second time axis and changing permissions, try [the transfer experiment](TRANSFER.md).

In a [separate pilot with two local models](DIRECT_RESULTS.md), positional JSON used about 37% fewer input tokens with the original keys. Both readers produced fewer fully supported answers. Report input size and supported answers together.

## Reproduce the comparison

Use a clean checkout, CPython 3.12 and Node.js with npm. The example uses a POSIX shell and a fresh virtual environment. On Windows, activate an equivalent Python 3.12 environment first. Dependency installation needs package access. These experiments run locally without model credentials.

```sh
git clone https://github.com/EgorovNikita/ktb.git
cd ktb
python3.12 -m venv ../ktb-env
. ../ktb-env/bin/activate
python -m pip install --only-binary=:all: --require-hashes -r requirements-ktb002.txt
python -m pip install --only-binary=:all: msgpack==1.2.4
npm ci --ignore-scripts --no-audit --no-fund
python -B -m ktb.sufficiency run ../ktb-study
python -B -m ktb.sufficiency verify ../ktb-study
```

Open `../ktb-study/summary.json`. Compare the `cut10` and `full` projections. Use a fresh output directory for each run. Record `git rev-parse HEAD`, the question family, access policy, encoding and tokenizer with any result.

## Can you drop the time of a revocation?

A version exception is withdrawn on day 5 and the report arrives on day
7. A review of day 6 can change from `allow` to `block` when the report
arrives. Hiding that report must yield `denied` with no citations.

Run the [dependency study](COMPATIBILITY.md) from a checkout with Python
3.12. This study needs only the standard library. Use new paths.

```sh
python -B -m ktb.compat plan ../design.json --seed 211 --question-seed 613 --blocks 16
python -B -m ktb.compat run ../design.json ../compat-study
python -B -m ktb.compat verify ../design.json ../compat-study
python -I -B controls/recount_compat.py ../compat-study
```

On these 16 synthetic blocks, every representation answers the six
familiar probes for **128/128** histories. Move the probes between the
early and late dates and the full representation still gets **128/128**.
Without the revocation's registration date at most **96/128** exact
vectors remain recoverable. Keeping only the final revocation state
lowers that ceiling to **80/128**. Each vector includes all six decisions
and their complete citations. The variants within a block are related.
The shortened histories can cite a withdrawal before the original
registration. Keep them inside the experiment.

To integrate the reader, call `ktb.compat.decide(history, query)` inside a
trusted application with a fresh local policy. For a separate answer
process, use [the scoped packet interface](COMPATIBILITY.md#using-a-reader).
The output includes per-question scores, byte costs and collision pairs.

## Try a change in permissions

A receiver can reuse a message. The application supplies a new local access decision for each read. Run this Python snippet in the same environment from the repository root.

```python
from ktb.transfer import design, wire

history = design.cases(34, 1)[1]["history"]
packet = wire.encode(history, "positional", "full", "short")
receiver = wire.Receiver(packet)
for access in ("open", "O2", "open"):
    row = design.question(10, 10, access)
    result = receiver.read(row["query"], design.policy(history, row))
    print(result["memory"]["trace"]["issue"])
```

Expect `None`, `denied`, `None`. The middle read hides the decisive observation. The receiver must avoid promoting an older observation to take its place. These fixtures assume a trusted receiver allowed to hold the full history.

## For researchers

- [Representations](REPRESENT.md) measures bytes and tokens at explicit message boundaries. [Direct reading](DIRECT.md) describes the separate model protocol.
- [Necessity](NECESSITY.md) changes one fact at a time. [Sufficiency](SUFFICIENCY.md) asks which questions are still answerable from identical messages.
- [Transfer](TRANSFER.md) varies effective dates, registration dates and local access. Start with the small offline run, then use fresh seeds for evaluation.
- [Baseline results](RESULTS.md), [generalization](GENERALIZE.md) and [provenance](PROVENANCE.md) document earlier controls. The package version and experiment identifiers evolve separately.

## For developers

Start with a [synthetic history](ktb/sufficiency/depot.json) and a [reader](ktb/transfer/reader.py). Define what your application must preserve before comparing encodings. For a release gate, require exact citations. For archival use, compare the reconstructed history including types. For a model, count the final text it receives as well as the transmitted bytes.

The [mapping guide](ktb/MAPPING.md) explains the exchange profiles and limits. [Personal Intelligence Memory](https://github.com/EgorovNikita/pim) provides a standalone decision-history reader. [Agent Communication Benchmark](https://github.com/EgorovNikita/acb) studies when agents need to exchange information.

For the repository checks, run `python check_release.py` and `python -m unittest -q`. The [verification workflow](.github/workflows/sufficiency.yml) includes intentionally corrupted evidence. The [historical reproduction commands](REPRODUCING.md) cover the original comparisons and controls.

## Author, citation and license

Created by [Nikita Egorov](https://github.com/EgorovNikita). If you use KTB in research, cite **Nikita Egorov, *Knowledge Transfer Benchmark*** and include the commit you studied and the experiment identifier. The [citation file](CITATION.cff) provides machine-readable metadata.

Copyright 2026 Nikita Egorov. Original project materials are licensed under [Apache-2.0](LICENSE). Third-party materials and dependencies retain their respective licenses and notices.
