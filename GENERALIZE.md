# KTB-005/2 · What must a reader retain?

A case supplies one canonical byte string to a fixed reader. The response has a typed status and value, a set of event IDs, the corresponding source IDs and a diagnostic field. An exact answer can have the wrong provenance. A supported answer must also meet the evidence contract. A legitimately empty trace stays empty.

## Primary design

Each run has 128 pairs of questions. Within a pair the accepted history stays fixed and exactly one of `as_of`, `known_at`, `subject` or `attribute` changes. The two operations are `release` and `handover`. For each query axis and operation, all four ordered positive/negative outcomes occur equally often. Two generation blocks and two histories per cell yield 64 cells. Each cell has a budget of four construction attempts. Duplicate histories are counted. Invalid construction fails the run. There is no filtering by reader outcome.

Public development has two familiar blocks. The local audit and private profiles each have one familiar block and one reserved block. Each of the latter profiles therefore has 64 pairs per split, with 32 switch pairs and 32 stable decisions per split. Required source sets must differ even when the action is stable. Both directions of a proof swap must fail. Separate fixed controls include four pairs where the same evidence remains valid.

## Which interactions qualify?

A structural scan proposes candidates. A reserved pair needs one qualifying side on a queried decision path. An unrelated history can contain the same structure and still be familiar. The qualifying side and mechanism stay with the judge.

- **Delayed rule in a scoped chain.** A visible terminal rule replaces the middle rule of a two-edge chain. The applicable scope must match the request. Immediately before registration the middle rule must prevail alone. Moving terminal registration beyond the actual cutoff must restore that rule.
- **Successful check of a superseded choice.** A visible positive check of the old choice precedes replacement. A second visible scoped check on the old choice must become the winner if only its target changes to the new choice. An expired, future or weaker check cannot qualify by itself.

The generator tests a specific intervention on one side. This does not imply that each ancestor or every earlier check is indispensable. `review/verify_witnesses.py` separately reconstructs the two histories for each seeded local case, checks reference answers after SDK import and verifies equal observed bytes after masking the affected field. It does not import private cases.

## Field controls

Each run adds eight pairs per intervention. Every pair changes one coordinate in one assertion or query. Full observations must differ. The projected reader sees the indicated field removed from the query or from all eligible wire records. Equality is checked after SDK import, including all remaining metadata and ordering. The predecessor relation is reversed on the wire, so its native representation can move between two records.

- `target` redirects a successful or failed check between an expired and an active choice. Mask `ext.ktb.target`.
- `expiry` moves the exclusive end across the requested day. Mask `native.tValidTo`.
- `priority` changes which check takes effect last. Mask `native.tValidFrom`.
- `registration` changes the winner among equally effective checks. Mask `native.createdAt`.
- `scope` changes the requested recipient. Mask `query.qualifiers`.
- `predecessor` changes which rule an expired correction retired. Explicit ends keep other dates stable. Mask `native.supersededBy`.
- `role` changes a competing rule into a fact. Mask `ext.ktb.kind`.
- `absence` changes a rule's applicability. The fallback needs an empty trace when no usable rule remains. Mask `ext.ktb.qualifiers`.

Each of the first six axes contains four switches and four evidence-only changes. Each of the last two contains eight switches. Total coverage is 40 switches and 24 stable decisions per run. These controls have a separate denominator.

## Noise and scale

For each primary run a balanced subset of 32 original pairs becomes `matched_reference`. One variant moves the registration of an already expired record. A second adds one to four records under a different scope and shuffles the history. Both keep queries, truth, decisive IDs and exact source IDs fixed. The accepted packet must change. The subset is repeated evidence. Exclude it from any count of new primary cases.

The separate `mixed` run combines ten original acceptance and challenge histories and then adds renamed copies to reach 20 and 40. Only the original 70 questions are scored. A change in the answer, source or cited event fails the check. The separate `balanced` run covers four query axes and five operations in 160 pairs. For each operation and axis there are four occurrences of each underlying state across 16 questions. A and B have different supported values, C has conflicting evidence and D lacks the requested evidence. The two action operations may map different states to the same fallback. The full panel covers 15 ordered state combinations per operation. Two empty sides would lack an incompatible proof, so DD is excluded. It deliberately tests a Boolean versus the same spelling as text in `current`, and a known choice with no rationale in `reason`.

## Readers, accounting and bounds

`stock` and `safe` receive the complete delivered records. Strict `safe/v2` distinguishes missing scope from a declared global scope. `sparse` is the frozen historical reader. `latest_scoped` retains scope but loses expiry and relations. `native_rank` also loses scope and uses a fixed positional rule. `constant` receives the single-field mask and always answers `check`. Its score is an example of a fixed strategy.

The ledger permits one reply per policy and distinct byte string across the whole run. It validates projections before dispatch. Scoring binds the reply to the full input, checks the original facts, verifies that cited events justify the answer and enforces the exact source set. `false_grants` is a subset of `ungrounded_grants`. A correct action with an invalid proof can be ungrounded. Never add those counts.

When two observed inputs are byte-identical, the same committed reply must serve both sides. If the required source sets differ, one reply can prove at most one side. If the typed answers also differ, it can match at most one answer. A stable decision can match twice. The 50% ceiling concerns these equally weighted, incompatible pairs under the stated observation boundary. It gives no universal bound on other tasks, individual guesses or a reader with an additional information channel.

## Inspect examples

From the project root, run the following Python snippet. The zero-based indices refer to the committed public file with SHA-256 `f7b15b4b635f6741e6ef7f2392e3837bd994db28e4706566cceb5f165f5a5ef7`. Each row includes both inputs for every policy, required traces, responses and proof errors.

```python
import json
from pathlib import Path
batch = json.loads(Path("runs/public-005/observations.json").read_bytes())
index = {"as_of": 30, "known_at": 28, "subject": 25, "attribute": 26,
         "target": 152, "expiry": 168, "priority": 153, "registration": 155,
         "scope": 154, "predecessor": 159, "role": 149, "absence": 157}
axis = "target"
row = batch[index[axis]]
assert row["axis"] == axis and row["status"] == "switch"
assert row["inputs"][0]["constant"] == row["inputs"][1]["constant"]
print(json.dumps(row, indent=2))
```

For comparisons of future representations, freeze corpus and query commitments before encoding. Separate lossless source recovery, supported answers, safe decisions and resource use. Retain family-level results, the uncompressed control and identical denominators. Do not select a representation using these public seeds and then describe the same seeds as a blind evaluation.

