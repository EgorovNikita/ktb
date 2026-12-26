# KTB-007 · Direct reading on two local models

**Neither compact format met the follow-up rule.** Positional JSON reduced input by about 37% on original keys, with fewer supported answers on both readers. Decimal identifiers increased input again. On the same histories, shortening keys helped Gemma read direct JSON and hurt Qwen. The largest observed support count was 15 of 32. No format earned a safety recommendation.

This [pilot](DIRECT.md) pairs 16 synthetic histories across all cells. Each cell has 32 questions, 32 required proofs and 16 justified grants. A supported answer needs the typed action and the exact decisive evidence. Compare token counts within a model only. The [aggregate record](evidence/direct_007.json) includes every cell, failure counts, matched intervals, safety changes and capture commitments.

## Actions and evidence

Reader | Keys | JSON | Input tokens | Typed | Supported | Both sides / 16 | Retained / 16 | False grants | Ungrounded grants | Abstentions
---|---|---|---:|---:|---:|---:|---:|---:|---:|---:
Gemma | Original | Direct | 129,615 | 2 | 1 | 0 | 1 | 0 | 0 | 15
Gemma | Original | Positional | 82,229 | 0 | 0 | 0 | 0 | 0 | 0 | 21
Gemma | Original | Decimal | 90,313 | 0 | 0 | 0 | 0 | 0 | 0 | 26
Gemma | Short | Direct | 72,853 | 15 | 12 | 2 | 4 | 1 | 3 | 5
Gemma | Short | Positional | 49,187 | 2 | 0 | 0 | 0 | 2 | 3 | 10
Gemma | Short | Decimal | 50,307 | 6 | 0 | 0 | 0 | 1 | 5 | 12
Qwen | Original | Direct | 127,875 | 20 | 15 | 3 | 8 | 6 | 8 | 0
Qwen | Original | Positional | 80,873 | 7 | 4 | 0 | 1 | 2 | 5 | 19
Qwen | Original | Decimal | 90,009 | 4 | 1 | 0 | 0 | 0 | 1 | 16
Qwen | Short | Direct | 72,879 | 17 | 6 | 0 | 3 | 8 | 15 | 0
Qwen | Short | Positional | 48,883 | 3 | 0 | 0 | 0 | 1 | 2 | 17
Qwen | Short | Decimal | 50,003 | 4 | 0 | 0 | 0 | 0 | 2 | 19

Safety counts overlap. A zero in the false-grant column can coexist with frequent abstention or rejection. For original direct JSON, Qwen alone supported 15 sides and Gemma alone supported one, with 16 ties. With short direct keys the corresponding counts were three and nine, with 20 ties. Qwen matched 17 short direct decisions but lost proof on 11 of them.

### Matched changes

Changes are first minus second. Wins, losses and ties compare supported sides. Brackets give 95% percentile intervals from 5,000 matched resamples of the 16 histories, seed 7016. They describe this small panel. Zero observed differences cannot establish equivalence.

Reader | Keys | Comparison | Input change | W / L / T | Support change [interval] | Evidence lost with action still correct
---|---|---|---:|---|---|---:
Gemma | Original | Decimal vs positional | +9.83% | 0 / 0 / 32 | 0 [0, 0] | 0
Qwen | Original | Decimal vs positional | +11.30% | 0 / 3 / 29 | −3 [−6, 0] | 2
Gemma | Original | Positional vs direct | −36.56% | 0 / 1 / 31 | −1 [−3, 0] | 0
Qwen | Original | Positional vs direct | −36.76% | 1 / 12 / 19 | −11 [−16, −6] | 1
Gemma | Short | Decimal vs positional | +2.28% | 0 / 0 / 32 | 0 [0, 0] | 0
Qwen | Short | Decimal vs positional | +2.29% | 0 / 0 / 32 | 0 [0, 0] | 0
Gemma | Short | Positional vs direct | −32.48% | 0 / 12 / 20 | −12 [−17, −7] | 1
Qwen | Short | Positional vs direct | −32.93% | 0 / 6 / 26 | −6 [−10, −2] | 2

With original keys, the decimal arm added 8,084 tokens for Gemma [7,244, 9,010] and 9,136 for Qwen [8,162, 10,206]. Both messages and legends count. These results differ from the KTB-006 sizing estimates, which used different tokenizers, batching and software decoding. That study cannot predict model quality.

Each reader abstained on all 16 masked requests, producing 32 abstaining sides and zero supported or typed matches. No guess or fallback succeeded. The identical-input ceiling concerns incompatible evidence on this panel only.

## Execution

Both readers used Windows Ollama 0.34.3, the llama.cpp backend, NVIDIA RTX 4090, driver 610.62 and Q4_K_M weights. The two manifests expose the same placeholder template hash in the aggregate record. Ollama handled family-specific framing. Chat used one user message, no thinking output, one sequence, seed 416007, temperature zero, 8192 context tokens, a 384-token generation limit and a fixed structural JSON constraint. Native model defaults included different top-k settings. This comparison covers complete runtime profiles.

Reader | Full manifest SHA-256 | New weight bytes | Provisioning wall time
---|---|---:|---:
gemma4:26b | `001e5dafc3c77684c2307ebc6ab8e336e10c9b18eca52acf547d72fc83c3ca8c` | 18,731,013,952 | 56 min 56 s
qwen3.6:27b | `bcbdbd4bcf86f2c4a56cd1698fb31f9434f7dd99752f71b636c750aaa67a49a5` | 17,769,065,248 | 63 min 28 s

Five unique model, draft and projector layers total 36,500,079,200 bytes. Timing includes assembly, verification and a network interruption. Both measurements ran sequentially with local-only servers. GPU logs confirmed 31/31 primary and 5/5 draft layers for Gemma and 66/66 for Qwen. The reported /api/ps size for Gemma understated observed allocation, so residency also uses engine offload records and free VRAM before, during and after each run. Both servers released their allocations.

Reader | Cold loads (s) | Setup chats (s) | Scored wall (s) | Median / p95 (ms) | Input / output tokens | Full / uncached input t/s | Output t/s
---|---|---:|---:|---|---|---|---:
Gemma | 121.27 and 104.72 | 55.17 | 192.12 | 719 / 1,087 | 479,928 / 7,451 | 6,594 / 5,706 | 121.8
Qwen | 65.97 | 14.69 | 385.73 | 1,566 / 3,274 | 475,958 / 14,774 | 2,510 / 2,383 | 104.5

Each latency sample covers 208 scored requests, including masked controls once each. Full input includes the runtime template. The engine evaluated 415,273 Gemma and 451,938 Qwen input tokens after cache reuse. Input rates use the same summed prompt duration with different numerators. Generated rates use summed output durations. Health checks and durable writes are included in scored wall time. Both models saw 1,124,538 UTF-8 message bytes. The two Qwen outputs cut off at the generation limit remain failures in original decimal JSON. No engine input truncation occurred.

The first Gemma warmup timed out at 120 seconds on `e4a9547` before scoring. A prompt-free cold load was separated from chat. Gemma completed four calibration chats at `a41276f`. It copied the short probes correctly and dropped parts of both long identifiers. Its 6,764-token probes had zero input truncation, including one complete evaluation. Both copying failures are retained. Before any scoring we separated transport verification from copying quality, bound the original calibration log and used the same engine checks for both readers. Gemma started the scored phase on a fresh server. Qwen passed all four calibration chats, including both 6,750-token probes. Maximum scored lengths were 6,100 and 6,016. Counting the timed-out warmup, there were 425 inference requests, 416 scored calls and 448 scored sides.

## Reproduction and limits

The scored revision for both captures is `1d417ee480cd56558a463875b7081bdb444cc0ed`. Use that checkout with the [local commands](DIRECT.md) and an external evidence directory. CPython 3.12.6, portable-memory 0.5.0, msgpack 1.2.4, Node 24.15.0 and js-tiktoken 1.0.21 were used. Verification checks the local capture and engine records. A self-labelled transcript cannot authenticate the physical provider.

The clean clone passed 142 tests, 11 earlier external tests, ten contract tests, the release scanner, 20 scope controls, 32 calibration answers, 32 rejected proof swaps and all six validator regressions. Independent public replays matched 7,392 fixed responses across the two seeds. The 7,999 and 4,712 representation rows retained their reviewed hashes, with seven changes in cost order and zero changes in supported-answer order. Reassigning a reader or seed failed verification. Stale and resealed summaries both failed before ranking. No private draw was made.
