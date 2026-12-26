# Can yesterday's exception still justify this installation?

An application depends on a compiler, which depends on a runtime. The runtime
is too old. An exception for this exact installed version starts on day 3.
A later report says that it was revoked on day 5. On day 6 a reviewer has
the exception but has yet to receive the report. With the report on day 7,
the answer about **day 6** changes. A reader must distinguish when a change
applies from when the reviewer could know it.

## Versioned input

KTB-011 uses two synthetic profiles. The portable **depbridge/1.0.0** profile
has one directed path with 1 to 8 edges. The query starts at its first node.
The local **depgraph/1.0.0** profile accepts directed acyclic graphs, including
disconnected parts. A query may start at any named node in that graph.
These profiles evaluate a concrete installation. They do not select a
version to install. The earlier Depot studies retain their own vocabulary.

A history W contains exactly `protocol` and an ordered array `facts`. Each
fact has `id`, `source`, `kind`, `project`, `since` and `seen`. The table
lists every additional field.

| Kind | Fields | Meaning |
| --- | --- | --- |
| requires | parent, child, minimum | A global edge from a component to its dependency |
| version | component, version | A reported installation in one project |
| waiver | rule, accept, until | An exception for one requirement ID and installed version |
| revoke | waiver | A withdrawal targeting one waiver ID in the same project |

Exchange UTF-8 JSON with unique keys, exact field sets and no implicit
conversions. Integers range from 0 to 9007199254740991, including ticks,
versions and minimums. A Boolean cannot supply an integer. Names, fact IDs,
source IDs and query IDs consist of 1 to 96 ASCII letters, digits, dots,
underscores or hyphens. The reserved project `*` occurs exactly on global
requirements. Fact IDs are unique. Each fact has its own distinct source.
There are 1 to 4096 facts, no repeated edges, no cycles and no versions
outside the declared topology. Every reference must resolve to its stated
kind. Each project has at most one waiver per rule, with until greater than
since. Each waiver has at most one revocation. Trusted intake rejects
malformed records even outside a queried subgraph.

A query specifies `qid`, `project`, `root`, `as_of`, `known_at` and
`local`. The trusted caller supplies local review status `reviewed` as a
Boolean and a duplicate-free list `hidden` of source IDs in this history.
Supply them anew on each call. A batch has 1 to 4096 distinct query IDs.
Policy is absent from the transferred history.

## Selection and evidence

1. On a validated request consider a fact visible in time exactly when
   `since <= as_of` and `seen <= known_at`. Starting at the root, traverse
   every visible outgoing requirement. Include each traversed edge and
   every visible version observation in this project for each reached node,
   including the root. Continue traversal through missing or contested nodes.
2. On each edge whose child has exactly one distinct installed number below
   the minimum, consider a visible waiver for the same project, edge ID and
   installed number. Its end is exclusive. Include an applicable waiver and
   its visible revocation, if present. A revoked waiver cannot excuse a
   violation. An expired waiver contributes neither record. Check all edges.
   Union supports by ID at a shared dependency.
3. An unreviewed request or a hidden required source gives `denied` with
   empty evidence and sources. Replacing a hidden dependency with an older
   observation would expose an unauthorized result. Otherwise prefer
   `conflict` for conflicting installed numbers, then `unknown` for a missing
   installation, then `block` for any uncovered violation, then `allow`.
4. Return exactly `qid`, `status`, `evidence` and `sources`. Both lists are
   sorted, distinct and complete. Compare each against the original records.
   A format error fails the request before any business decision.

A trusted gate holds the complete history and decides which support can
cross into the answering step. A denied packet has only a request ID and a
denial flag. The callable reader consumes packets from that gate. It cannot
establish who is authorized to call the gate or to store the full history.
No credential handling or production policy service is included.

## Using a reader

Install from this repository with `python -m pip install .` or run from
the checkout. Only trusted code should read the whole input. This
example takes a generated case from the [README run](README.md#can-you-drop-the-time-of-a-revocation).

```python
import json
from pathlib import Path
from ktb.compat import prepare, answer, audit

with Path("../compat-study/cases.jsonl").open(encoding="utf-8") as source:
    case = json.loads(next(source))
history = case["history"]
for query in case["queries"]["familiar"]:
    packet = prepare(history, query)
    result = answer(packet)
    audit(history, query, result)
    print(result["status"], len(result["sources"]))
```

For this case the statuses are allow, block, denied, block, block, denied.
In a separate reader send only the packet over a protected channel.
The verifier needs the raw history and belongs on the trusted side.
Identify a study by its Git commit and design digest alongside the
package version. The program launches a receiving process and a second answering process
with fresh working directories, separate from the evaluator. It sends
one question at a time. This is data separation within trusted local
software. It does not sandbox arbitrary code.

## What varies

Before testing, keep the design file outside the result directory.
The plan fixes two seeds, a clock window and the number of generated
blocks. The eight baseline blocks are fixed. Each generated block has
an independent random stream for the installation and a separate one
for naming. Lengths cycle from one to eight edges. The last edge fails
its minimum. In every third block with more than one edge, another
violation can keep the verdict unchanged even when the citations change.
Each block crosses three pairs of values.

- Withdrawal registration is early (10–19) or late (30–39).
- Its effective tick is independently early or late.
- The waiver accepts the exact installed version or misses by one.

The same fact order and labels serve the eight variants. Order varies
between blocks. Each history includes a version from a different project.
To screen for duplicate histories, replace component names by positions,
resolve IDs and references, subtract the first clock tick and compare
sorted groups of project facts. Each source uniquely identifies one fact.
For queries the overlap screen discards names and retains the two clocks,
review state and kinds of hidden records. Familiar and new probes are
shared across arms and cohorts by design. Repeated reads test policy changes.

The familiar family checks tick 8, both clocks at 45, hiding and restoring
the withdrawal at that cut, expiry at 50 and review withdrawal. The new
family moves one or both clocks between 20 and 29 with a late comparison
cut in 40–49. It then hides the withdrawal, reopens access and hides a
requirement. The question seed and window specify the intermediate cuts.
The canonical record of each request is in `cases.jsonl`.

## Reading the results

One trial sends an ordered history as positional data with its field
dictionary and decoder instruction. The four arms are `full`, `no_seen`,
`no_since` and `final`. Only the withdrawal changes. The latter three
omit its registration, its effective tick or both, respectively. A
receiver fills each omitted tick with 10, the lower bound in this design.
This conservative choice can refuse an otherwise authorized request.
These projections are experimental controls. Use the complete history
when deciding access.

The README plan yields the following results on its 128 generated
histories. Each new vector consists of six answers. The status column
ignores support. The exact column checks status and both lists for every
question. W checks every typed scalar and array position, independently
of query answers. Each pair is measured correct / finite ceiling.

| Arm | Familiar exact | New status | New exact | W |
| --- | ---: | ---: | ---: | ---: |
| full | 128 / 128 | 128 / 128 | 128 / 128 | 128 / 128 |
| no_seen | 128 / 128 | 100 / 100 | 96 / 96 | 4 / 64 |
| no_since | 128 / 128 | 100 / 100 | 96 / 96 | 4 / 64 |
| final | 128 / 128 | 80 / 88 | 80 / 80 | 0 / 32 |

The difference between 80 and 88 for the final status vector is important.
A fixed decoder can lose information that a different decoder could use.
The full calculation groups identical transmitted bytes and identical
questions including local policy. Within each group a deterministic
receiver can give only one vector. Its largest target frequency is the
maximum number of successes on that group, attainable by a table for
this finite design. Summing these maxima gives the reported ceiling.
W uses no query side information. Cases are equally weighted, with
eight related variants per block. These results have no population
interpretation beyond this design.

For an exact-answer example, keep a matching waiver. Change only the
registration from early to late while asking with a late effective cut
and an intermediate knowledge cut. Without registration, both messages
are identical. Only the early one includes the revocation. A second
blocking rule can obscure this difference from a status-only check.
In each lossy cell `witness.cases` gives zero-based indices into
`cases.jsonl`. Read both `trials.jsonl` rows for those indices and that arm.
Compare their three literal message frames and their queries. The full
arm supplies the two target answers at `witness.coordinate`, or compare
the two original histories for W. The `change` array names the fact
position, field, old value and new value.

### Cost at the transmission boundary

The following totals cover 128 histories and 768 new queries. Each
standalone history pays for one dictionary, one instruction object and
one data frame. Each read pays for a query with local policy. Count
canonical UTF-8 bytes with one LF per frame. Replies are reported
separately. There is no assumed cross-history cache.

| Arm | Dictionary | Instructions | Data | Queries | Total input | Replies |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| full | 36,736 | 7,680 | 202,968 | 128,768 | 376,152 | 375,984 |
| no_seen | 35,840 | 9,216 | 202,584 | 128,768 | 376,408 | 370,656 |
| no_since | 35,712 | 9,472 | 202,584 | 128,768 | 376,536 | 370,656 |
| final | 34,816 | 10,368 | 202,200 | 128,768 | 376,152 | 358,464 |

Smaller payloads bring no net input savings here. The final arm also
produces 48 additional denials. The `premature_citations` column counts
queries that cite at least one fact before its actual effective or
registration tick. The full arm has zero such queries. Dropping either
clock causes 64 of 768 and dropping both causes 160 of 768. These are
errors inside the trusted synthetic comparison. Never use the reduced
histories for disclosure decisions. A smaller reply caused by a refusal
does not represent equally useful work. This byte count excludes local process
framing, software distribution and transport security. No model is called.

## What the checks establish

`verify` binds to the separate design, regenerates cases, reruns isolated
endpoints, checks the intended reconstruction, independently selects
required facts by a relational fixed point and recomputes all summaries.
`controls/recount_compat.py` imports no product modules. It sorts literal
messages, recounts from the measured full arm and checks counterexamples.
It relies on verification for the correctness of that arm. A new manifest
alone cannot authorize an altered source or score.

The tests exhaust 1,280 combinations on one edge across five version
configurations, two waiver matches, two withdrawal states, four effective
cuts, four knowledge cuts and four access settings. Separate examples
exercise forks, shared dependencies, late rules and malformed histories.
The finite counting argument concerns the specified equality classes.
The tests establish agreement only for exercised inputs. No proof for a
different decision profile carries over to arbitrary dependency graphs.
