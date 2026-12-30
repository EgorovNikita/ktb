# Returning to a changing plan

From a checkout with CPython 3.12, run the following commands.

```sh
python -B -m ktb.continuation
python -B -m ktb.continuation --deny
python -B -m ktb.continuation --budget 64
python -B -m unittest tests.test_continuation
```

At tick 3 the approval permits preparation. A withdrawal effective on day 2
arrives at tick 5. A new process asking about the same day at tick 6 should
stop and cite withdrawal-83. A denied read has empty sources. An answer of
null with missing fields means abstention. Never infer permission to write.
Even a successful historical answer only describes that cut. Recheck live
authorization, ownership, revision and the durable effect key at commit.

## Trusted holder API

```python
from ktb.continuation import Session

session = Session("target", budget=1024)
cards = [dict(rev=1, goal="ship", stage="approved", owner="lee",
              source="approval-71", since=1, seen=1)]
policy = dict(actor="lee", read=True, act=True, now=3, until=4, hidden=[],
              as_of=3, known_at=3, journal={})
result = session.read(cards, policy)
if result["missing"] or result["answer"] is None:
    print("Request fresh evidence")
else:
    print(result["answer"])
```

Supply one complete immutable published prefix for a single task and a
fresh policy and effect journal per call. Pass restart=True on loss of
memory. The session retains only the static reader instruction. The holder
validates each snapshot, excludes hidden sources and refuses fallback if
the winning source is unavailable. A hidden name reused in any card field
also protects that card. Session rejects a hidden actor before sending the
question. Treat validation failures as a stop. The action grant ends at until. A pending
goal requires reconciliation even if its owner changes. A done goal stops.
Use short ASCII identifiers (letters, digits, dot, underscore and hyphen,
1 to 96 characters). Only a proposal may have a null owner. Revision numbers
are positive, clocks nonnegative, all below 2**53. Invalid inputs raise
ValueError. The caller authenticates the complete prefix and ensures a
stable policy during a synchronous call, including any follow-up. Untrusted
receipts or cached results are unsuitable as authorization.

## Protocol continuation/1

Use a fresh directory. Omit --pilot on all three commands for confirmation.
Record the freeze digest separately. For reproduction add --seed-file
pointing to the previous seed.txt on the run command only.

```sh
python -B -m ktb.continuation.study freeze ../sample --pilot
python -B -m ktb.continuation.study run ../sample --pilot
python -B -m ktb.continuation.study check ../sample --pilot
```

The operator commits to an OS draw after freezing, sends the trusted
worker one prefix and question at a time, closes the measurements and
reveals the seed. Family and branch labels, future input and the oracle
stay outside the worker. A cooperative in-process reader sees only the
exchange. The process boundary does not defend against hostile local code.
The check command regenerates cases and checks coverage, answers, expected frames
and wire sizes. It cannot authenticate timing or provenance. Compare records with
an independently retained manifest or repeat the run for stronger checks.

The pilot uses one family. Confirmation uses 48 new draws, 12 per length
8, 32, 128 and 512. Randomized revision depth, publication dates, delayed
effect, actor and source identifiers vary within a fixed synthetic design.
Eight branches share an initial approval. The six reads cover initial
selection, scheduled cancellation, activation, recovery after another
change, a historical cut and fresh state. Policies include role changes,
expiry, revocation and unavailable sources. Simulated lost replies leave
pending entries until resolution. No action is executed. Only the instruction
survives warm reads. Recovery on read four reloads the durable prefix.
Arm order rotates by family and branch. No prior measurements are pooled.

Compare the unchanged addressed lookup with a detail request (target),
all permitted visible revisions (full), the last four permitted revisions
before date filtering (handoff), and a two-time index with inline evidence
(index). The latter builds prefix maxima over effective dates in arrival
order and charges the serialized scratch index to preparation. It rebuilds
on every snapshot. All methods use the same schema and current policy.
A separate unrestricted scan adjudicates the full answer including owner,
stage, version, goal, source and next step. A missing frame always counts
as a loss. The primary measure is the fraction of complete six-read
sequences at 1024 bytes per read. Also report 4096. Treat each family as
one unit. Compare costs over all sequences and on paired successes.
Require zero unsafe results, passing controls and no lost exact baseline
reads before considering fewer bytes and requests. Retain the default
when cost tradeoffs remain unclear.

Wire bytes are actual UTF-8 frames with LF including instructions, requests,
responses, follow-ups and fitting error frames. Reader output and operator
IPC are outside reader context. Preparation counts serialized holder inputs,
engine inputs, snapshot, reload and attempted frames. Storage measures
serialized durable history plus any fixed window, separately. Nanoseconds
cover each holder call including gate and preparation, excluding process
launch and IPC. Cold means empty schema cache. Timings depend on the machine
and order. These descriptive trials imply no general minimum, model quality,
statistical power or formal proof.
