# KTB-006/1 · Representation and recovery

## Population and boundary

Freeze codec settings before evaluating either seed. The public pilot (416005) has seven panels. Each block charges one packet for every distinct history within it. Each packet batches its own queries once. Costs are shared across policies.

Panel | Packets | Questions | Input
---|---:|---:|---
labelled | 10 | 70 | Hand-labelled acceptance and challenge histories, legacy stock only
balanced | 160 | 320 | Pre-SDK sources, five operations, four states
development | 128 | 256 | Accepted stock objects decoded from the public 005 query pairs
fields | 120 | 128 | Decoded intervention pairs, including eight shared histories
mixed_10, mixed_20, mixed_40 | 1 each | 70 each | Same questions, increasing counts of renamed copies

There are 421 packet instances and 984 question instances per profile including repeats. Keep related histories and the scale ladder separate. The second seed (416006) regenerates development and fields through the pinned SDK, giving 128 primary pairs and 64 field pairs from known templates. The labels and queries stay with the coordinator. Encoders take a history alone and have no cross-packet dictionary. Only after serialization does the coordinator construct a request. Decoders receive the rendered packet and the fixed format definition. Tests round-trip histories between fresh processes.

The existing stock reader handles the restored records. Strict safe runs alongside stock except on labelled. The judge checks the original history, restored history and original keys. Exact requires a typed match. Support also requires valid events and sources or an admissible empty trace. A false grant is already included among ungrounded grants. Count a pair once if both sides pass. Intact records compare canonical typed contents under each original key. Full equality additionally preserves record order and field presence. Dangling event or document links count as broken and remain visible to the reader. A witness establishes dependence on the tested decision path only.

## Arms

The original 11 reversible profiles are direct compact JSON, Indexed, typed TSV, header rows, day rows, positional rows, decimal IDs, MessagePack, and gzip levels 1, 6 and 9 on direct. Cross direct, positional and decimal IDs with identity and gzip level 6, sharing existing cells. The two added arms raise the total to 13 reversible profiles. Signed day offsets use the minimum effective date. Positional names, event references and document references are local to the packet. U and H encode lowercase UUIDs and 24-digit lowercase hexadecimal identifiers as arbitrary-precision decimal strings. L escapes literals. Reconstruct the padded key and require a canonical round trip.

Use fixed gzip MTIME 0 and OS byte 3 to reproduce the Unix streams on Windows. The 1 MiB limit applies to raw, inflated and canonical decoded bytes. Reject excessive declared sizes, overflow, truncation, trailing members, invalid Base64, duplicate records and noncanonical re-encoding. A well-formed deletion can be a different valid history. Detect it by comparing the result against the committed source on the judge side.

Six destructive controls use direct JSON after blanking document text, removing option events, removing target and replacement links, or keeping the newest 75%, 50% or 25% of events. Round up per packet, order ties by descending key, preserve original order among survivors and keep referenced documents after event selection. Measure realized size and recovery. No nominal fraction is a byte budget.

## Cost and output

The plan records revision, dirty state, script and data identities, versions, legends and batching. Wire counts encoder bytes. Text counts rendered UTF-8 bytes with padded Base64 for binary. Decoded counts canonical JSON bytes. Payload measures rendered text alone. Inline measures instruction, format legend, framing, history and canonical queries in one string. Assisted measures the same task with the common JSON legend and canonical decoded history. Both tokenizers process each whole string. The actual reader takes structured objects. Input tokens reflect hypothetical prompts. Provider framing, replies and retries are outside these estimates. Direct model quality, latency, throughput and provider charges are NOT_RUN.

Report densities as 1,000 times summed intact events or documents divided by summed cost. Use wire bytes for transport yield and assisted tokens for estimated decoded yield. JSON null and an explicit reason indicate a zero denominator. CSV uses empty cells and the undefined column. Compare packet costs once, subtracting baseline from candidate. Report the median delta, wins, ties and losses and the change relative to the baseline total. The per-reader Pareto frontier minimizes cost, false and ungrounded actions while maximizing supported singles and pairs, retained justified actions and intact events and documents. It uses no weighted index. The transfer comparison prints strict sign reversals as [first profile, second profile, first seed delta, second seed delta]. A tie has no sign.

A fresh directory starts with plan.json. The completion receipt is written last. Verification requires the exact file set, source revision and environment. It reconstructs packet identities and decisions, independently counts records, bytes, full requests and tokens in a separate order, sums complete pairs and compares every report file. The replay shares the codecs, locked tokenizers, judge and export formats with the writer. The 7,157 original rows have a separate external digest over the pilot schema. Extra profiles, broken-link counts and label commitments are outside that projection. Different zlib streams can fail this compatibility gate even when decoding is correct.

## Diagnostics outside scoring

The masked control removes history and the changing query coordinate, then checks byte equality of the complete requests. One fixed reply per policy and distinct byte string must serve both sides. Each pair rejects both swapped proofs. A single reply can support at most one side with incompatible required sources. Typed correctness has that bound only for switches. Stable decisions can both match. This argument requires equal weights, equal visible inputs and no side channel.

The option lookup compares Boolean true and the string "true" with a named receipt. The separate key requires value, source and text. Direct preserves both. Removing options collapses the inputs. This tests a missing obligation without modifying any KTB-005 label.

## Validator contract

Version 6 binds to the KTB-005/2 plan, components, suite, SDK adapter, mapping and snapshot. Historical acceptance is limited to pinned artifacts after structural checks. Current callers use --current and an expected mode. The known isolated aggregate is checked locally only. Arithmetic cannot certify process isolation or the authenticity of submitted bytes. Public verification derives projections, truth and the distinct policy/input ledger from the actual observations.

Group membership comes from typed leaves. Additive counts reconcile against disjoint leaves. For n pairs and x successful singles the both-success count lies between max(0,x−n) and floor(x/2). With c within-pair collisions there are b = 2n−c possible distinct requests. For every nested subset the distinct count d and the reuse count b−d are both monotone. If the parent has zero reuse then no subset may lose even one request. Equal memberships agree. A minimum-cost disjoint cover checks partition upper bounds. Overlapping groups are never summed. Matched references repeat primary evidence and sparse expired notices reuse matched requests. Summary verification normalizes CRLF to LF and checks the full ordered view including its final newline.
