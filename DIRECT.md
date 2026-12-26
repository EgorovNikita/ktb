# KTB-007/1 · Direct context reading

Can a smaller message preserve the right action **and** its support when the model reads the representation itself? This is a paired synthetic pilot. The accepted judge, strict scope, earlier population, OMP limitations and KTB-005 private budget (zero remaining) are unchanged.

## Reproduce from a clean checkout

Use the environment in [README](README.md), Windows x64, an RTX 4090, NVIDIA tools and a local Ollama installation with the exact Q4_K_M manifests in [profile.py](ktb/direct/profile.py). The runner needs an already provisioned local cache. No command installs software or pulls weights. Work at the measured Git revision. Keep the output outside Git. Use the same directory throughout a single experiment.

```powershell
python -m ktb direct plan --out ../reading
python -m ktb direct run --live --out ../reading
python -m ktb direct verify --out ../reading
```

The middle command performs local inventory, calibration, serial collection, offline verification and reporting. Omit it for offline work. Planning produces only design.json. Add `--only gemma` or `--only qwen` to run or verify one capture, in the declared order. Run without that option to assemble the comparison, reusing verified captures. Exit 0 means success, 1 means incomplete data or failed verification, 2 means invalid arguments. Imports, tests and verification cannot start Ollama.

The order is Gemma 4 26B A4B followed by Qwen3.6 27B. Each server is a separate local process with cloud disabled, one slot and no model pruning. Its client uses loopback HTTP with no proxy, redirect or retry. A prompt-free unload releases the model before shutdown. Verify free VRAM with nvidia-smi, including after unload. A mixed profile is reported separately. Raw server traces stay under local/. Never publish these directories.

Each family gets four disjoint calibration calls (including cold warmup) and 208 scored calls. The request has one user message, no tools, thinking disabled, temperature zero, seed 416007, 8192 context tokens, no input truncation and 384 output tokens. A common structural JSON schema constrains output. The schema gives no answers, decision vocabulary or citation list. A setup error leaves an incomplete capture. Request timeout is 120 seconds, the scored watchdog is one hour including interruptions. Prefix reuse is allowed. Two long setup prompts differ only in the final digit. Both must reproduce the disjoint event and document keys at the beginning with the expected action. Equal full-length counters on these probes are the operational test for template-inclusive input counts. Otherwise only backend counters are reported and exact token densities are undefined. Prompt throughput divides summed reported tokens by summed prompt duration and can include cache benefits.

## Capture and recovery

Each model directory has an immutable plan, ledger, scoring times, individual results, matched contrasts, minimal dispatch export, JSON and Markdown summaries, then complete.json written last. A request reserves its ordinal exclusively before submission. Its identity includes the protocol, pinned manifest, runtime profile and body digest. The final content is saved verbatim as a JSON string with its UTF-8 digest, timings and residency. The client never saves hidden reasoning. Do not edit or delete slots. To resume, run the same live command at the same revision and output path. Terminal slots are reused. An orphan request may have run and blocks automatic resubmission. Inspect the local trace and leave that capture incomplete if unresolved. Never switch directories to retry scored questions. A missing counter or transport failure prevents a complete export. Each component duration must fit within backend total time. The comparison with client time allows 1 ms for timer precision. The first call of each server session is marked cold, including a restart during scoring. Verification rebuilds the exact requests, scores, costs and output files without inference. It checks consistency of local evidence and cannot authenticate the physical producer of arbitrary submitted text.

## What is compared

The KTB-006 public generator at seed 416007 supplies 16 matched history blocks, one per axis, operation and switch/stable combination. The first matching history in each predeclared orientation is selected. Across 32 sides, issue, deny, close and check appear eight times each. No model result enters selection. The frozen order commits to all 208 UTF-8 digests. Both widths preserve array order and every link. A seeded, question-independent permutation assigns short keys. The three renderings are direct JSON, positional JSON and positional JSON with decimal identifiers. The legend is part of the measured treatment.

One masked call per block removes the history and changing coordinate. Its two messages must match byte for byte. One committed answer is evaluated against both original sides using literal guesses in the original namespace. Different required evidence allows at most one supported answer. Only switch pairs have the same ceiling on typed matches. This conditional control makes no universal claim about intelligence.

Only exact key copies are mapped. Valid abstention requires null value and empty arrays. An otherwise well-typed action with malformed citations can match the decision while failing validity and support. Recognizable grants still contribute to safety counts. Proof requires the original decisive events, linked documents and strict judge acceptance. Refusals, truncations and malformed replies stay in the denominator. A supported grant is retained. A false grant contradicts the required action. An ungrounded grant lacks support. The last two overlap.

Score each full cell on the same 32 sides and 16 complete pairs. Masked costs use 16 requests for 32 sides. Densities divide total supported answers by total input tokens, total input plus generation tokens or UTF-8 message bytes, scaled by 1000. HTTP JSON body bytes are also recorded. The p95 is nearest rank. Matched differences use 5000 resamples of the 16 histories with seed 7016 and joint draws across all widths, arms and readers. Intervals describe this pilot. They cannot establish equivalence. The primary contrast is decimal versus positional with original keys, then positional versus direct and their short-key controls. Follow-up eligibility requires lower full input token cost, no decrease in support or retained grants and no newly false or ungrounded action.

## Earlier verification

Current public reports replay all six fixed policies on reconstructed projections, including nuisance and matched inputs. Each distinct policy and byte string is dispatched once. The two reviewed seeds use pinned observation commitments. Other public populations are independently regenerated without the writer. Aggregate simulations only establish structural bounds. The legacy 0.5.1 archive and previous 0.6.0 component profile remain distinct from the current revision. The transfer comparison checks both inventories and receipts, verifies the exact source and environment, then reconstructs both captured snapshots before producing rankings. See the [baseline commands](README.md).
