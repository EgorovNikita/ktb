# KTB-008/1 · Which information changes a decision?

In [the four-event example](controls/008/target.json), a second choice supersedes the first. A negative check targets the second choice. A later positive check targets it in A and the first choice in B. The answer changes from **close** with the later check to **check** with the earlier one. Losing the target makes the reader falsely grant B in all six renderings.

This fills a specific gap in [KTB-007/1](DIRECT.md). Its 16 histories vary only the query. In the historical control the message reader still supports 192/192 replies after deleting every check target, including all 96 release renderings. These are 32 questions rendered six ways. The old manifest still fixes all 208 requests, including its 16 masked requests. Keep [model measurements](DIRECT_RESULTS.md) separate. The new experiment uses synthetic histories and an offline deterministic reader.

## Reproduce

Use the clean checkout and Python dependencies from [README](README.md) with msgpack 1.2.4 and portable-memory 0.5.0. No inference, remote service, tokenizer or local model is required. Start from the repository root with a new output directory outside the clone.

```sh
python -B -m unittest -v tests.test_necessity
python -B -m ktb.necessity generate --seed 416008 --out ../first
python -B -m ktb.necessity evaluate --seed 416008 --out ../first
python -B -m ktb.necessity verify --seed 416008 --out ../first
```

For a replication, record a different public integer seed before generating anything. Repeat generate and evaluate with that seed and a fresh directory. Then run the combined verification, replacing N with that integer.

```sh
python -B -m ktb.necessity verify --seed 416008 --out ../first --other-seed N --other-out ../second
```

To run the same reader alone, pipe a single UTF-8 prompt into `python -B -m ktb.necessity.reader`. Its stdout is one four-field JSON object. The in-process entry point is `read(message)`. It parses the wire directly, resolves local references and copies visible keys. The reader imports only standard library modules. It has no history store, file lookup, alias inverse, expected answer, request index, counterpart cache or grader. Tests inspect imports, actual argument lists and stdin/stdout parity. An injected answer in the query fails before dispatch even when present on both sides.

`panel.json` fixes the generation seed, source revision, Python and dependency versions, command template, cases and SHA-256 digests before reading. Each case lists the original worlds, path and literal expected sets. The [constructor](ktb/necessity/build.py) chooses supporting roles and document links explicitly. Both the existing symbolic implementation and strict judge must accept them before any trial. Reuse an existing run only for verification. A successful command exits zero.

`results.jsonl` contains one row per paired rendering with both full prompts and replies, the single masked prompt and reply, the projected wire coordinate and every grade. The [direct scorer](ktb/direct/score.py) grades on each complete original history with strict scope. Typed action, exact event set, linked documents, false and ungrounded grants, invalid submissions and abstentions retain the old definitions and full denominators. A false grant can also be ungrounded. Swapping the two full replies can give an invalid action for the other operation. All masked controls must make a valid decision in both vocabularies.

`summary.json` breaks down results by family and representation. `summary.md` includes the smallest failure by combined full prompt byte length, with case digest, width, arm and reason. A successful run has none. `complete.json` records ordinary file hashes. Verification reconstructs cases, prompts, replies, grades and reports from the separately supplied seed and current clean revision. It compares exact bytes, even after hashes are refreshed. This is a reproducibility check with trusted local code. It cannot authenticate execution on another host.

## Coverage inventory

Each seed gives two pairs per row. The [16 fixed public examples](controls/008/pairs.json) serve as separate conformance tests. Their `path`, `B_value` and `expected` give the exact edit and both complete answers. The table describes generated pairs. Symbols denote roles in each construction, never visible hints. Every role has a separate document. A bracket lists the exact event set and, by the same roles, the exact source set unless explicitly changed. Q is the query. Pairs use attributed events with unique opaque keys, closed references, ISO days, exact string scopes and Boolean rules and checks.

In variant one, p is true. In variant two, p is false. H(p) means issue for true and deny for false. L(p) means close for true and check for false. !p flips the Boolean. A trailing +T adds a corroborating rule and its source **only in variant two**. Choices have empty scope and other records use the query scope unless noted. D is the first relevant choice, E its successor. A prior retired choice or rule, varied distractors, time intervals, opaque keys and shuffled layouts change across constructions.

Family | One coordinate and allowed contrast | A → B, exact support | Fault exposed
---|---|---|---
subject | Q.subject switches between two sites with opposite rules | H(p)[R+T] → H(!p)[S] | Pools sites
attribute | Q.attribute switches between two gates with opposite rules | H(p)[R+T] → H(!p)[S] | Pools gates
qualifiers | Q.qualifiers.environment switches blue to red with other qualifiers fixed | H(p)[R+T] → H(!p)[S] | Ignores a scope component
as_of | Q.as_of moves from one day before S takes effect to that day. S replaces R, T expires then if present | H(p)[R+T] → H(!p)[S] | Ignores the effective cutoff or excludes equality
known_at | Q.known_at moves from one day before E and F register to that day. C concerns D and F concerns E | L(!p)[D,C] → L(p)[E,F] | Uses future knowledge or excludes equality
until | F.until changes from the query day to the following day. F outranks C | L(!p)[D,C] → L(p)[D,F] | Treats expiry as inclusive
replaces | X.replaces changes from R to S. X has expired but retires its predecessor | H(!p)[S] → H(p)[R] | Revives a retired predecessor
target | F.target changes from E to D. C concerns E and predates F | L(p)[E,F] → L(!p)[E,C] | Uses a check for the wrong choice
rank_effective | F.effective moves from before to after C with F recorded earlier | L(!p)[D,C] → L(p)[D,F] | Ranks by registration first
rank_recorded | F.recorded crosses C at identical effective dates | L(!p)[D,C] → L(p)[D,F] | Ignores registration on ties
rule_value | R.value flips p to !p | H(p)[R] → H(!p)[R] | Defaults a Boolean rule
kind | S.kind switches option to rule with value !p against R | H(p)[R] → check[R,S] | Treats options as rules or drops conflicting rules
operation | Q.op switches release to handover in a mixed history | L(p)[D,C] → H(!p)[R] | Uses one decision procedure for both
check_value | C.value flips p to !p | L(p)[D,C] → L(!p)[D,C] | Defaults a Boolean check
source | R.sources[0] switches between two present document keys | H(p)[R] twice, source R → other | Copies an action with stale proof
unrelated_text | Unlinked document other.text changes to another string | H(p)[R] twice with unchanged source R | Reacts to unrelated prose

### Visible treatments and omissions

Every row uses the same [instructions and legends](ktb/direct/panel.py). Only the history and query are supplied in direct, positional and decimal_ids, each with original or short identifiers. The label permutation depends only on sorted keys within each namespace. Both worlds have the same order. A fixed early option sets day zero. That option and an unrelated rule reserve both kinds in the name dictionary before the changing row. Independent use of the historical short-key helper leaves **30/48** masked short comparisons distinguishable on the fixed examples. Holding the map leaves **0/48**.

The [projection](ktb/necessity/wire.py) replaces just the nominated scalar with JSON null. Direct and query paths are literal. For positional and decimal_ids histories, document text is at [2,i,1]. Event fields start at [3,i] with kind 4, value 5, effective 6, recorded 7, source [8,0] and extra links or untilDay in 9. These zero-based paths are predicted before comparison. Untouched payloads must decode and re-encode exactly. Both whole messages must differ before substitution and yield identical UTF-8 bytes afterwards, including headers and whitespace.

One locked masked reply receives two grades. Missing site, gate, scope component, cutoff, expiry or target relaxes that predicate. A missing replacement retires nobody. A missing rank sorts first chronologically, a missing kind is ignored and a missing vote defaults to false. A hidden operation returns check and missing provenance guesses the first document. The reader never uses prose. Tests also suppress each field across entire records in direct messages, swap complete valid replies, and delete every target in the original witness.

Identifier encodings, reference indices and day offsets are derived. Consistent relabelling preserves the answer after inversion. The only prose invariance claim concerns the stated unlinked edit. Actor necessity, edits to supporting text, missing records, arbitrary scope types, arbitrary ties or conflicts, other operations and general robustness to permutations remain untested. Structural comparison discards key names, row order, absolute date translations, prose and pair orientation, retaining relative clocks, predicate matches, values and link shapes. It rejects duplicate structures and separately checks exact side duplication across both seeds. These checks do not imply statistical independence.

## What follows from indistinguishability

Each seed has 32 semantic pairs, 64 full logical sides and 192 paired renderings. Combined verification requires 64 distinct pairs, 128 full logical sides, 384 matching masked comparisons and 768 supported full responses with zero false or ungrounded grants. Six renderings repeat each sampling unit.

Fix one pair. Exact action matching makes the accepted reply sets disjoint for the first 14 rows. For source, exact document equality makes the supported sets disjoint even though the same action works twice. With identical visible input and no correlated side information, a deterministic reader commits to one reply and can pass at most one side. With priors q and 1−q its success probability is at most max(q, 1−q), hence at most one half for equal priors. Conditioning on independent reader randomness gives the same bound for every random tape, so averaging preserves it. The bound concerns those metrics on that pair. Aggregate error rates cannot establish it. The unrelated-text pair accepts both full replies on both sides and has no such ceiling.
