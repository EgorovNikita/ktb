# KTB-010/1 · Two clocks and local access

Can a receiver answer a different family of questions after the sender has gone away?
The experiment sends a synthetic history once. A trusted receiver applies a fresh local
policy to each later request. A separate evaluator compares complete typed answers and
restored histories. This protocol coexists with [KTB-009/1](SUFFICIENCY.md). The package
version and the experiment protocol have separate lifecycles.

## Reproduce

Use the [repository environment](README.md#reproduce-the-comparison) with CPython 3.12,
pinned Python dependencies, Node and the locked npm installation. Run these commands
from the repository root with fresh external paths on a trusted local filesystem.

```sh
python -B -m unittest -v tests.test_transfer010
python -B -m ktb.transfer generate ../design --seed 10105 --question-seed 50001 --groups 4
python -B -m ktb.transfer run ../design ../study
python -B -m ktb.transfer verify ../study
```

All three commands work offline. Seeds are unsigned integers below 2^256. Groups range
from 1 through 64. Add `--smoke` to **generate** for seven regression cases plus all
requested generated blocks. This smaller run is marked in the plan and summary. The
workflow tests a smoke run and changes a raw evidence source, updates the checksum and
requires semantic rejection.

Use a separate run for the six earlier forms and their original coverage.

```sh
python -B -m ktb.sufficiency run ../prior
python -B -m ktb.sufficiency verify ../prior
```

## Design and claims

[The generator](ktb/transfer/design.py) uses two independent random streams selected by
the two input seeds. It reuses the 320 factorial histories, then creates eight variants
per new block. Each block contains a chain of two to four choices and two Boolean checks,
one document per event and a spare document. Varying the seed changes dates, targets,
decision values and source assignments. The last choice cycles through a route string,
false, zero and an empty string across successive blocks. All keys are fresh within a
block and stay fixed across its variants. D1 is the root, D2 its successor, O1 and O2
the first and second checks **in the generated source**. Bind roles to keys before
permuting rows. The last decision can be later in the chain than D2.

Each block crosses two root registration days, both O1 outcomes and O2 targeting the
head or its immediate predecessor. The first block uses days 9 and 11. Later blocks use
9 and 11 or 11 and 12. O1 takes effect on day 5–7, O2 on day 8–10. Both are recorded
on day 7–9. In the first block O1 targets the head, so a change to its outcome matters
on March 7 even when the answer on March 10 is unchanged. Event and document labels
are replaced by occurrence numbers for semantic duplicate checks, preserving all links
and row order. The design rejects a repeated semantic history. This check is specific
to the fixed generator order.

The four transfer slices cross `base` and `generated` with `familiar` and `novel`.
Familiar questions use March 10 with knowledge through days 9, 10 and 11. The eight
novel questions mix later knowledge, cuts before the ninth, earlier effective dates,
a hidden predecessor, hidden evidence, two hidden observations and missing review.
Question records contain both dates and the simulated receiver policy. The 45-question
`grid_mixed` crosses effective days 7, 8, 10 with knowledge days 9, 10, 11 and open,
hidden D2, hidden O1, hidden O2 or unreviewed access. Its `grid_open` subset has nine
questions. The `hidden_latest` stress case hides O2 on 10/10. O2 is the maximum only
in some histories. The full base grid requires 14,400 M and 2,880 R answers.
Overlapping families share evaluations. Do not add their counts together.

One example is one history and its **entire** ordered answer vector. For transfer,
keep a block and all its renamings together across splits. The factorial base is one
regression group. A generated group passes only if all eight variants pass. Neither
repackaging nor repeated queries create new observations. To run a prospective study,
commit to separate seeds, versions, treatments and a selection rule outside the
experiment before revealing a holdout. Check disjoint semantic hashes and question
families against development, then classify any inspected material as regression.
The CLI alone cannot establish blindness. These are finite synthetic results.

## Trust boundary and answers

All input files, result files, decoded histories, dictionaries and diagnostic controls
belong to a **trusted evaluator**. The sender receives a history and the treatment only.
The [receiver](ktb/transfer/wire.py) decodes syntax, supplies only visible-vocabulary
records to the [reader](ktb/transfer/reader.py) and normalizes returned references. The
reader gets no answer labels, inverse map, case ID, filenames, seed or question grid.
The trusted local replay can inspect hidden records to rank evidence. Only authorized
replies may leave this boundary. Raw transport and negative controls are unsuitable
for public disclosure. The Python API assumes a trusted caller and does not sandbox
code or authenticate access. The caller must supply local policy independently.

```python
from ktb.transfer import design, wire

history = design.cases(34, 1)[1]["history"]
message = wire.encode(history, "positional", "full", "short")
receiver = wire.Receiver(message)
for access in ("open", "O2", "open"):
    row = design.question(10, 10, access)
    result = receiver.read(row["query"], design.policy(history, row))
    print(result["memory"]["trace"]["issue"])
```

The example prints `None`, `denied`, `None`. Never cache a policy decision. The encoder
does not select access. Restricted reads return JSON null for R and never dispatch a
release task. A missing review yields `unreviewed`. Day boundaries are inclusive,
at midnight UTC. The supported carrier has one subject and topic, a single unqualified
choice chain, Boolean checks with one environment and one resolved source per event.
The validator rejects intraday strings, floats, duplicate IDs, unresolved links,
unsupported fields and branching. Separate incomplete-qualification controls exercise
missing choice qualifiers and an unspecified check environment.

* **R** uses the existing release rule. The independent reference is
  [the KTB judge](ktb/reader.py). Compare the status, typed action and all sorted
  event and source references, including tied decisive checks.
* **M** first cuts both clocks and scope. No choices gives `unknown`, missing choice
  qualification gives `indeterminate` and a visible chain with a gap gives `conflict`.
  Hiding the resolved head gives `source_unavailable`. Nonconfirmed replies have
  null payload and source fields, unverified implementation, empty trace records and
  the status as issue. A hidden predecessor still participates in graph validation.
  For a confirmed head, take the greatest (effective, recorded) check rank matching
  target and environment. Handle absence, incomplete maxima, ties even with equal
  outcomes, then a denied unique maximum, in that order. Only a usable maximum yields
  observed or mismatch. Compare every field including explicit nulls and ordered
  trace. [The evaluator](ktb/transfer/oracle.py) walks the successor chain and sorts
  evidence separately from the reader. A memory reply grants no action permission.
* **Both** interleaves R then M on open questions and M alone elsewhere. **Release**
  omits restricted questions. A family without R has only M and W profiles.
* **W** is the entire decoded history, including array order, documents and links.
  Canonical JSON distinguishes false, zero, empty strings, missing fields and nulls.

## Projections and limits

Full direct, positional and decimal-key formats use native keys on the open grid and
both transfer families. Generated histories also use full direct short keys with a paid,
bijective dictionary. The original-key direct form covers every family and projection.

| Projection | Information sent | Decoder |
| --- | --- | --- |
| full | All fields | Exact tree |
| drop | Root registration null | March 9 |
| cut10 | Recorded through March 10 | March 9 if true, March 11 otherwise |
| cut10_11 | Through March 10, March 11, later | March 9, 11, 12 respectively |
| drop_early | Remove strictly dominated checks with the same target and scope | Keep remaining events |
| drop_latest | Remove the unique globally greatest check, retaining ties | Keep remaining events |

Dates refer to March 2025. All documents remain. The deletion controls encode without
knowing the eventual question or access rights. On complete qualifications, deleting
a dominated check is harmless for R and M when every removed, visible, relevant check
has a visible higher-ranked counterpart. This holds for the familiar family here.
It can fail immediately when either clock excludes that counterpart. It can also
destroy W even when every requested answer survives.

In base-145 and base-155 O2 wins at 10/10. After dropping O1 the messages coincide,
but at 07/10 the required answers are check with mismatch and close with observed.
On base-145, hiding O2 at 10/10 correctly gives unverified with issue denied.
Deleting O2 promotes O1 to mismatch. Base-125 has the same reduced message and
a different required response because its O2 targets the predecessor. Negative
controls stay inside the evaluator and cannot serve as safe fallback readers.

[Measurement](ktb/transfer/measure.py) groups equal complete message bytes, including
any dictionary. It rejects a class if externally supplied questions or policies
differ within it. A class is bad when its target vectors differ. The largest target
multiplicity in each class is the maximum correct count for one fixed prediction.
Summing gives `best` out of `n` under uniform history weights. This bound concerns
the observed support only. Each bad cell carries a pair of case IDs, matching
transfers in the corresponding trials file, and a differing authorized answer or
typed history path. `sufficient` means no bad classes. `exact` counts actual correct
vectors and `feasible` requires all of them. A separate thin-support unit test gives
a 32/32 ceiling but only 28/32 actual histories for cut10. The final block contains
only day 12 in the late bin, while the declared decoder always uses day 11.

## Evidence and cost

* `plan.json`, `cases.jsonl`, `questions.jsonl` and `families.json` specify the whole
  experiment. A result includes a copy. `*-gold.jsonl` contains trusted references.
* `summary.json` identifies each batch and trials file. Join by case ID and question
  ID. Each trial includes the transfer, restored tree, raw answers and error counts.
  Native-key replies already use normalized labels. Short-key trials also retain the
  normalized replies. `classes.json` lists class members by batch.
* Batch and family counters include wrong answers, false confirmations, invented or
  substituted observations, promotions after denial, wrong support, forbidden replies
  and omissions. These categories overlap. Missing means a required action, expected
  confirmation or expected evidence is absent. Full treatments require exact answers.
  Any forbidden release task or hidden citation fails the run.
* `costs.json` lists per-transfer lengths in trial order and per-request frames. Count
  UTF-8 bytes and locked js-tiktoken 1.0.21 o200k_base and cl100k_base tokens on each
  entire string, with no trailing newline. The receiver has the protocol and task
  implementations in advance. Each history pays for the legend, projection rule,
  payload and any alias dictionary once. Dictionary delta subtracts the cost before
  the dictionary suffix from the complete cost. Each allowed task pays for a canonical
  JSON request including protocol, task and query. Policy is local. The matrix gives
  totals only for feasible cells and also reports resending the full history with each
  request. W alone sends one history. Replies, model context, latency and dollar cost
  are outside this transport measurement.
* `complete.json` is written last. Verification regenerates the data, runs the
  decoders, grades answers, checks witnesses, retokenizes and compares every file
  byte for byte. Use an externally trusted plan hash for provenance. A fully
  regenerated study under different seeds is a different experiment.
