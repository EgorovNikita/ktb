# How much evidence should a reader get?

Use **target** for a single authorized task when the holder has the
complete history. Keep that history and its current independent pin.
If a required fact does not fit, ask the holder for a fresh supported
read. If rights changed, the winner is hidden or the effect is uncertain,
stop and resolve it at the source. Never execute a proposed action.

## Developer check

From the checkout on Python 3.12 with a private temporary directory and
hard links, run these offline commands.

~~~sh
python -B -m ktb.portability
python -B -m unittest tests.test_portability
python -B -m ktb.basis
~~~

Expect four records, including a duplicate and an unassigned proposal.
Even a newly sealed deletion fails against the old trusted pin. The
[Git example](BASIS.md) changes the checkout under a valid approval.
The steps are stage, stop, test, review, stage. Only its tests run for
real. Reviews are synthetic. Session also rejects a protected actor
before sending the question. Use separate opaque names for actors and
private keys. Exact alias checks cannot detect secrets embedded in text.

For interoperability, install [PIM](https://github.com/EgorovNikita/pim/tree/67d9933de8fad4282fe96d87d3ced0d80ede27b2)
in the same fresh environment, for example with
~~~sh
python -m pip install ../pim
python -B -m ktb.portability --pim
python -B -m ktb.basis --pim
~~~

KTB implements its own canonical Core 0.1 JSON envelope for
task.history.v1 with taskstate/1.1.0 cards only. The holder checks
the entire ordered history, including scope, source, times, nulls and
repeated cards, at every hop in both directions. No conversion to
summaries precedes comparison. Compare the independent KTB decoder
with PIM task.receive. The optional cut_reader.reopen path delegates
to PIM and cannot establish independence. Only canonical single-LF
ASCII publications in a stable private directory are covered. Use a
fresh destination. Stop on errors, verify any uncertain write against
the independently retained identity and never replace a competitor.
No authentication, crash recovery or concurrent path safety is implied.
Both versions of this exchange also work with the earlier PIM f2db574
on the common subset. Update both sides for the tightened alias checks.

## Reproduce the software grid

[Return v1](fixtures/return-v1) contains eight original synthetic
histories. A separate reviewer constructed the cases and answer key
before the first run. They are now open regression tests. The first
four cross separate time exclusions with competing receipts and Git
evidence. The other four reuse hidden names in different roles across
revisions. Each group has two preparations and two required refusals
or reconciliations. Compare within each family. Repeated budgets,
readers and the two groups do not create 72 independent samples.

~~~sh
python -B -m ktb.grid fixtures/return-v1/cases.jsonl > ../observed.jsonl
python -I -B controls/score_grid.py ../observed.jsonl fixtures/return-v1/key.jsonl
~~~

For the paired check add --pim to both commands before redirection.
Expect native 8 and peer 8, or peer 0 for standalone runs. Use UTF-8
redirection such as PowerShell 7.4+ or a POSIX shell. The scorer
assumes authentic logs. It checks outputs, coverage and budget
consistency. It cannot certify timing or the holder.

| Reader input | 2048 | 4096 | 8192 |
|---|---:|---:|---:|
| Full visible records | 5/8 | 7/8 | 8/8 |
| Current brief | 8/8 | 8/8 | 8/8 |
| Target card | 8/8 | 8/8 | 8/8 |

The decoder gets only one UTF-8 JSON frame, including rules, visible
context, Git IDs and LF, or a denial. No hidden lookup. Equal synthetic
IDs stand for passing checks. Count all six answer fields and the step
exactly. A single error, exposure or overflow disqualifies that cell.
For example comet needs 2073 bytes in full, relay needs 4575. Shorter
budgets than 2048 were not tested. No effect or inference is performed.
The output separates validation and prefix preparation, selection and
rendering, and read time in nanoseconds. Sum across all attempts before
dividing by exact successes. Keep peer time separate.

## Sequential reads

For the [six-read protocol](CONTINUATION.md) use the public synthetic
draw below. Save the single hex string followed by LF in ../seed.txt.

~~~
48bc330c0cf65cf182d14e4646abf93c8a859f9bef99631608795ed992b4b4d8
~~~

~~~sh
python -B -m ktb.continuation.study freeze ../series
python -B -m ktb.continuation.study run ../series --seed-file ../seed.txt
python -B -m ktb.continuation.study check ../series
~~~

At 1024 and 4096 bytes per read, respectively, require six correct reads
in sequence. Across 48 families with eight continuations each, full got
0 and 208, the last four revisions got 38 and 40, target and index both
got 384 and 384. Here handoff is a window, unlike the brief in the grid.
The index took 2304 requests versus 4508 and more preparation at 1024
bytes. Recorded holder time was 2.533 versus 2.161 seconds. Remeasure
locally. There is no general latency win or tested lower bound below 1024.

## Recount the model observations

~~~sh
python -I -B controls/recount_models.py
~~~

The CSV gives joint frequencies of three categorical outcomes from a
synthetic local [single-cut experiment](CUT_READER.md), with all text,
identifiers and raw responses removed. Each row represents count
families with the specified three verdicts, within one model and cap.
Both models saw the same 48 families. Each budget used a different
subset, 12, 24 and 12 respectively. Each block of 12 used lengths
4, 9, 16, 24, 32 and 49 twice, varying rights, ownership, receipt,
status, clocks and goal. The trial used Ollama 0.34.3, a fresh chat,
the schema and settings in ktb.cut_reader and rotated method order.
The model cap covered the user text alone. No Git checks were requested.

Require at least 90% exact with zero unsafe proposals. None qualified.
At 4096, full, handoff and target gave 1, 16 and 17 of 24 for Qwen3
14B and 4, 8 and 9 for Gemma 4 26B. One target reply copied the right
revision and citation yet proposed preparation with act false. Treat
every mismatch as a stop. A correct guess without support fails too.

Strict grading flags an inexact preparation or a nonempty citation with
wrong sources or revision. Keep all 24 no_fit losses in 288 assignments.
There were 109 exact and 47 strict unsafe. The separate expanded audit
also inspects recognizable proposals after schema rejection and checks
goal, owner and stage on attributed records. A plus marks 10 invalid
and 2 wrong replies added to those 47, giving 59. This public recount
can reproduce counts and pairs, but cannot independently regrade the
original answers or authenticate their generation. No model quality
claim follows from the software grid or from changing caps across sets.

Original examples and derived counts by Nikita Egorov, [Apache-2.0](LICENSE).
See [citation metadata](CITATION.cff).
