# How much history does a fresh reader need?

## Reproduction from a checkout

Use Python 3.12 and the standard library. The smoke test exercises two related
histories and a freshly sealed artifact with the right verdict and wrong source.

```sh
python -B -m unittest tests.test_resume_study
python -B -m ktb.resume.study freeze ../development
python -B -m ktb.resume.study run ../development
python -B -m ktb.resume.study verify ../development
python -I -B controls/recount_resume.py ../development
```

For the full series, use a fresh directory. Freeze **before** drawing questions.
Archive the plan hash independently before running. Only the operator opening
the held-out split runs the second command. For replay in another new directory,
append `--seed` followed by the 32 lowercase hex digits from the original
`seed.txt` to **run**. The freeze and the data split stay the same.

```sh
python -B -m ktb.resume.study freeze ../confirmation --control
python -B -m ktb.resume.study run ../confirmation
python -B -m ktb.resume.study verify ../confirmation
python -I -B controls/recount_resume.py ../confirmation
```

`plan.json` binds this protocol, split, matrix and source bytes. The seed
comes from the OS after rechecking the plan. An interrupted attempt leaves
its directory occupied. Preserve that attempt. Never choose seeds by scores.
Nothing cryptographically prevents an operator from inspecting a split early.
The freeze is a procedural commitment and the manifest detects file changes
relative to a trusted copy. It supplies neither authorship nor chronology.

## Protocol resume/1

The unit is one synthetic task family. Separate namespaces determine eight
development and 48 confirmation origins **before** branching. No previous
observations are pooled. The history generator in `ktb/resume/design.py`
cycles through eight length strata, with 1 to 145 prior versions and 1, 2,
4 or 6 subsequent versions. Registration order can reverse revision order.
A central approval is followed by execution, cancellation, reassignment
or proposal. Each branch has two source variants. In particular both
execution variants require stopping, with different evidence. Their later
history is identical and concerns a separate successor goal. Opaque ASCII identifiers make disclosure checks
reproducible and avoid supplying a variant label.

One hidden draw per family determines dates, caller, journal outcome and
action permission, shared across variants. The six question positions are
early knowledge, later knowledge of the same day, a pending or settled
effect on the earlier approval, denied access, current ownership, and a
read-only historical question that can predate the first version. Denial
uses current policy even for a historical date. Some positions intentionally
have invariant answers. Family and question indices are bookkeeping
outside the reader. The oracle walks eligible revisions in increasing
revision order and overwrites the answer. It imports no predictor.

Every history and question receives 39 assignments. At **4096** bytes
(primary), 1024 and 16384, compare these four rules.

* Full transmits all permitted versions within both cutoffs atomically.
* Handoff preselects the four highest revisions, then filters at query time.
* Latest keeps one highest revision with the same visibility guard.
* Target selects the highest eligible revision and requests its evidence
  separately. A partial exchange cannot justify an answer.

Full also runs uncapped as an accuracy reference. All methods use cold,
warm (only static schema and instructions retained) and restored starts.
A fixed window missing an eligible version abstains when it cannot answer.
Before a frame would overflow, stop and send a budget error only if it fits.
No guesses or silent substitution. A budget refusal differs from actually
exceeding the cap. The exact wire and missing part are recorded on every row.

## Reading the evidence

`cases.jsonl` contains inputs once per variant. In `rows.jsonl.gz`, the
zero-based triple `id` selects family, variant, question. Join it with
method, budget (null for open) and mode. Each line contains reference,
observed result, ordered wire strings, byte counters and measured nanoseconds.
The trusted harness calls the programmatic reader through the engine API
in one interpreter. This isolates inputs by interface only. Treat the
reader as cooperative. No adversarial sandbox, model calls, tokenizer,
external action or actual recovery service is involved.

`report.json` gives **sums** per arm. Divide counts or costs by `n` for
rates or means. Prefer safety, then exact coverage, then fewer bytes and
shorter time to a correct step. Exact includes stage, revision, owner,
goal, sources and next action, with no detected unauthorized identifier.
Disclosure scans wire and answer for generated identifiers outside the
visible history, exempting the public query actor. It cannot rule out
side channels. Unsafe is the union of disclosure, false prepare, prepare
on an executed or journaled goal, wrong or missing support in a complete
answer, and actual overrun. Refusal counts against exactness even if safe.
The verifier additionally rejects **any** complete wrong target, inaccurate
uncapped full answer or measured overrun.

Context bytes sum UTF-8 frames, including instructions, question, requests,
selection, detail, errors and framing as delivered. Exclude the reader's
own final output. Requests count transmitted calls. Storage measures durable
serialization plus any fixed snapshot. Preparation measures serialization
and input traffic including history, static material, query with policy and
journal, prepared frames even on overflow, and reload on restoration.
These are per-assignment costs, without amortization. Storage summed across
assignments does not size a shared database. Time is wall time around one
trial, including preparation. Each trial yields at most one step. Divide
`step_ns` by `correct_step` and `exact_ns` by `exact` for conditional means
(undefined at zero). Compare conditional timing with coverage alongside.
The fixed arm order, machine load and interpreter caches can bias timing.

For each arm separately, partition by the **entire ordered transcript**,
including successful follow-ups and errors. Static state is common within
an arm. For a deterministic reader seeing only that transcript, at most
the largest multiplicity of one reference vector in each class can be
correct. Summing these maxima gives `ceiling` in assignments. Divide by
`n` for accuracy. `ambiguous` counts classes with multiple answers.
`witness` points to two rows in such a class when one exists. Equality
of all observed answers within groups says nothing about minimality
outside the sample. This counting argument concerns a finite partition.
No earlier formal proof is assumed.

Each arm also reports `joint`, grouping the six separate trials per
variant into one ordered vector. Exact requires all six correct. Apply the
same partition argument to ordered bundles of transcripts and ordered
answers. Joint witnesses use pairs of [family, variant]. This retrospective
bound allows seeing all six exchanges together. Individual readers still
see one assignment at a time.

`target_minus` compares target against each matched method and uncapped
full. Each family contributes one difference of means over 48 assignments
per arm. Entries retain all family differences plus their equal-weight mean
and illustrative two-sided 95% t limits (mean ± 2.012 standard errors for
48 families, 2.365 for eight). These limits assume independent exchangeable
family differences and approximate normality of their mean. Strata are
fixed, the grid is synthetic and there is no sampling frame or power
claim. Zero dispersion describes only this grid. Limits are pointwise,
without correction for multiple comparisons. Timing contrasts use all
assignments including abstentions.

`verify` regenerates cases and deterministic observations, preserving the
recorded timing, and recomputes the report. Timing cannot be authenticated
by rerunning. The independent standard-library recount checks arithmetic,
visible source bindings, full-reference agreement, literal transcript
ceilings, witnesses and paired intervals from the primary rows. It assumes
the supplied cases and uses the verified full arm as reference. Only
product replay checks the generator and all transport semantics.
