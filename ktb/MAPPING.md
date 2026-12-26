# Exchange profile 1 · English edition

This local profile preserves the KTB-002 mapping. The sender retains a complete history, one source per fact and at most one successor per predecessor in Portable Memory. Every reference is local. No certification is implied.

## Historical pins

* [OMP draft 0.6.1](https://github.com/The-AI-Disclosures-Project/Open-Memory-Protocol/blob/main/core-protocol/SPEC.md), 2026-11-25, sections 1, 3, 4 and 6. Historical SHA-256 `831998b6c95079b88e7d823f567a889f471d696fa489873db26d9ea0ea3cc5ed`. The minimal subset excludes audit and ACLs. The directory manifest declares protocol_version 0.6, intent copy, selection history and files with path, kind and count. The sender computes rev over the canonical record before adding rev.
* [Portable Memory 1.2](https://github.com/MacPaw/portable-memory/blob/main/Spec/portable-memory-spec.md), sections 1–3 and 10. Historical SHA-256 `b880749be89c3cd016a16dc0f697c7a12d2e54a8518ce1087baf0f3b65d61848`. [SDK 0.5.0](https://pypi.org/project/portable-memory/0.5.0/) and [adapter](https://github.com/MacPaw/portable-memory/blob/f79de2f116443382414396fc6995a84aff2f845d/portable_memory/adapters/omp.py) are both from MacPaw. Adapter SHA-256 `c9313a99a89f016be0c777031d07e8a21748cc64acad51e6e195898b705eb598`.

## Fields

OMP memories.jsonl is indexed by identifier. The SDK imports items/episode.jsonl and items/fact.jsonl into separate stores. The accepted objects retain native wire names and extension data under ext.ktb.

Field | OMP | Portable Memory
---|---|---
Identity | Lowercase UUIDv5 in separate namespaces | Strip ep_ or fact_ for interpretation
Document | text/plain body | episode.details
Author | authored provenance ID or agreed body.actor | assertedBy suffix or agreed ktb.actor
Role | Agreed body.kind | ktb.kind, independent of claimClass
Subject and attribute | Agreed JSON body | subject and predicate
Value | Typed body.value | object string, parsed as JSON if ktb.jsonScalar
Scope | Agreed body.qualifiers | ktb.qualifiers
Start and registration | valid_from and created_at | tValidFrom and createdAt
Exclusive end | valid_until | tValidTo, remove only when ktb.derivedEnd and successor start agree
Reason | Agreed body.reason | ktb.reason
Source | supported_by document link | episodeID
Check target | Agreed ktb.checks link | ktb.target with fact_ prefix
Replacement | supersedes between separate identifiers | Invert predecessor's supersededBy

Calendar dates use UTC midnight. Undated documents use the technical time 2026-12-23T00:00:00Z. Owner and manager are human, assistant is an agent and probe is a system. Stock interprets absent qualifiers as empty. OMP scope concerns access.

## Paths and proof

Native records retain readable fields and links but lack the role vocabulary. All five operations are unsupported without that vocabulary. Agreed mode interprets option, choice, fact, check and rule. Current requires the typed value, scope and applicable replacements. Reason also uses rationale. Verified and release require a check of the selected choice in the requested scope. Handover requires a Boolean rule for the exact recipient. Supported claims require intact documents, attributed live assertions and verified provenance.

The external converter maps body to episode details, identifier to sourceID, created_at to ingestion and mention time, valid_from or creation to event time, valid_until to expiration and provenance to assertedBy. Episode expiration alone does not establish claim semantics. Original links, provenance and rev remain opaque in episode_ext.omp. The return adapter combines metadata with details. Returned records are graded under the OMP column. The SDK return manifest lacks mandatory files (§4.1). Diagnostic recovery through portablememory.memories checks counts and CHECKSUMS. Strict manifest status remains separate. Origin, selection and record differences are reported.
