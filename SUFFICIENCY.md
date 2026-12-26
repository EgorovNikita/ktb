# KTB-009/1 · What must a receiver retain?

A receiver sees the same four events once, then answers questions with different knowledge dates. **One threshold bit suffices for decision memory on March 10.** It loses the distinction between March 11 and 12 when the question moves to the 11th. Release still works with the date erased. Exact restoration requires all four dates.

This offline study extends [KTB-008/1](NECESSITY.md) without changing its reader, score or archived experiments. No model or external memory service participates.

## Reproduce

Use the repository root in a clean clone, Python 3.12 with an external virtual environment and Node (tested with 24.15.0). The first three commands install dependencies. Everything else runs offline. Choose an unused directory outside the clone.

```sh
python -m pip install --only-binary=:all: --require-hashes -r requirements-ktb002.txt
python -m pip install --only-binary=:all: msgpack==1.2.4
npm ci --ignore-scripts --no-audit --no-fund
python check_release.py
python -B -m unittest -q
python -B -m ktb.sufficiency run ../study
python -B -m ktb.sufficiency verify ../study
```

The run command constructs the public design, checks the symbolic release reference, runs the reader and writes the evidence. Verify regenerates everything, including token counts, from the checkout and compares exact bytes. Both commands print the Git revision and Python dependency versions. Record that output alongside the evidence. Identical artifacts can be verified across commits if the experiment still reproduces exactly. Integrity checks assume trusted source and tools. They cannot establish who executed a remote run.

For a standalone read, pipe one UTF-8 transfer followed immediately by one request into `python -B -S -m ktb.sufficiency read`. Standard output contains one JSON reply. Try this from the checkout after running the experiment.

```python
import json
import subprocess
import sys
from pathlib import Path

folder = Path("../study")
requests = json.loads((folder / "requests.json").read_bytes())
with (folder / "trials.jsonl").open(encoding="utf-8") as trials:
    trial = next(r for r in map(json.loads, trials)
                 if r["format"] == "short/decimal_ids" and r["projection"] == "full"
                 and r["index"] == 145)
message = trial["transfer"] + requests["10"]["memory"]
raw = subprocess.check_output([sys.executable, "-B", "-S", "-m", "ktb.sufficiency", "read"],
                              input=message.encode())
assert raw == trial["replies"]["10"]["memory"].encode()
print(raw.decode())
```

## Domain and scores

The [base history](ktb/sufficiency/depot.json) has two unqualified choices, a visible replacement D2 of D1, two Boolean checks O1 and O2 in blue and one source per event. D1 was recorded on March 9, 10, 11 or 12 of 2025. Each check independently targets either choice and succeeds or fails. O2 has effective and recorded days (8,8). O1 has (7,9), (9,7), (8,7), (8,9) or (8,8). These factors give 4 × 2² × 2² × 5 = 320 equally weighted histories. Dates denote midnight UTC. The effective cutoff is March 10. The three knowledge dates 9, 10 and 11 give 960 distinct questions across histories. Each question uses the same reviewed, unrestricted local policy. We reuse results to form ordered vectors for three fixed families.

* **R** uses the existing release rule, including the decision and all tied decisive checks. The action alone has a separate score. The strict grade also requires status, exact event IDs and exact document IDs.
* **M** is restricted to this two-choice chain, topic, subject, environment and access policy. Filter both clocks inclusively before checking closure. A missing visible predecessor gives conflict, no payload, no citations and an empty trace. Otherwise confirm the head. Among its visible matching checks use the maximum (effective, recorded). Zero candidates or tied maxima leave implementation unverified with issue absent or ambiguous. A unique maximum gives observed or mismatch. Compare every field including explicit nulls, ordered record trace, issue, both sources, value, body and reason. A memory reply confers no authority to act.
* **Both** requires R and M together for every question.
* **W** compares the entire original KTB tree with the decoded tree. The experiment uses JSON strings, integers, Booleans, nulls, arrays and objects. Sorted object keys ignore insertion order. Arrays retain order and multiplicity. Canonical serialization distinguishes missing fields, nulls, empty values and Booleans from integers. W needs no query.

[Construction](ktb/sufficiency/design.py) determines the winners from assigned targets and the fixed clock table before the message reader runs. The [sender](ktb/sufficiency/wire.py) receives the history and treatment only. The [reader](ktb/sufficiency/reader.py) gets exactly one string with a format legend, decoding instructions, data, task and query. Only the evaluator holds cases, role information, original histories and gold. It freezes the transmitted string for reuse, dispatches once per distinct input and grades against each matching history. Fixed questions and instructions are identical within a treatment, so grouping on the complete transfer bytes gives exactly the same classes as grouping on all visible requests.

Each treatment runs with original and short labels in direct, positional and decimal ID formats. The reader copies visible labels. The judge resolves each returned identifier separately, preserving trace order. For W, the short vocabulary has a [public nine-key dictionary](ktb/sufficiency/wire.py) fixed before the experiment. No per-history dictionary travels to the reader. Short-label recovery outside this fixed alphabet would require additional information. Cost comparisons use original labels only.

The [boundary checks](ktb/sufficiency/judge.py) reconstruct the payload with the existing codecs and an independent table for the one projected coordinate. They check the original input for mutation, pin the approved headers and requests, and reject extra changes. All six byte partitions must match the canonical projected partition. The declared decoding policy picks the earliest consistent date, even in a lossy class. A separate comparison checks every reply and reconstructed history against the corresponding construction before accepting a run.

## Distinguishing examples

Zero-based case indexes refer to `cases.jsonl`. The [tests](tests/test_sufficiency.py) run both tasks over stdin and stdout on all three pairs for March 10.

| Cases | Single edit | Release | Decision memory |
| --- | --- | --- | --- |
| 145 → 225 | D1 recorded 10 → 11 | close with D2 and O2 throughout | confirmed and observed → conflict |
| 157 → 159 | O1 recorded 7 → 8 | close throughout, add O1 to D2 and O2 | observed → ambiguous |
| 159 → 149 | O1 true → false | close → check with both checks | identical confirmed reply with ambiguous checks |

Thus full R can lose M and full M can lose R. A correct action alone can even miss a changed release proof.

## What the bounds mean

Fix an ordered query family, a profile and a representation C. Write Y for the required vector or tree. A perfect decoder exists exactly when every class of equal C has a single Y. Necessity follows because a decoder must give one answer to the same input. For sufficiency, map each image value to the unique target in its class. This existence argument does not test a particular program.

With uniform histories, a fixed prediction in a class can recover at most the largest multiplicity of any Y there. Choosing a most frequent Y separately per class attains the sum of those maxima when the distribution is known. Independent randomness takes a weighted average over predictions in each class and cannot exceed its maximum. The denominator is 320 entire vectors. One wrong component loses that vector. The measured decoder and this bound are computed separately.

For fixed remaining fields, D1 visibility patterns distinguish two states on day 10, three on days 10 and 11, and four on days 9, 10 and 11. Each differing bit changes confirmation into conflict or vice versa, so fewer M states would merge incompatible targets. Both has the same lower bound. The threshold constructions below attain these counts. One constant suffices for R because D2 always supersedes D1 when both are visible, and remains the choice when D1 is invisible. W distinguishes all four dates directly. These are minima for one coordinate under fixed surroundings. They give no lower bound on the byte size of a whole message.

## Measured results

All 5,760 full release grades, 5,760 action grades and 5,760 full memory grades passed. Each format gave the following bounds. The measured earliest-day decoder attained them in every cell. R scored 320 throughout. M and Both coincide. W is invariant across query families.

| Mode | Classes | M on 10 | M on 10+11 | M on 09+10+11 | W |
| --- | ---: | ---: | ---: | ---: | ---: |
| drop · null | 80 | 160 | 160 | 80 | 80 |
| cut10 · recorded by 10 | 160 | 320 | 240 | 160 | 160 |
| cut10_11 · through 10, 11, later | 240 | 320 | 320 | 240 | 240 |
| full · exact date | 320 | 320 | 320 | 320 | 320 |

The three-value code merges March 9 and 10. On day 9, case 65 confirms D2 but case 145 reports conflict. The two-value code merges March 11 and 12. On day 11, cases 225 and 305 split in the same way.

Per rendering, over 960 individual questions, drop produced 480 false confirmations, 336 invented observations and 480 wrong link sets or traces. The corresponding counts were 160/112/160 for cut10, 80/56/80 for cut10_11 and zero for full. These categories overlap. They describe a deterministic policy on constructed data.

## Transmission cost

The receiver has the protocol implementation and standard JSON decoder in advance. Each history pays for one entire transfer string, including mode, format, thresholds and decoding instructions. Each question pays for its full task instructions and query string. Both sends two requests per day. W sends none. Count the two kinds of strings separately at the actual message boundaries, without model wrappers, replies or transport framing. [tokens.cjs](ktb/represent/tokens.cjs) uses locked js-tiktoken 1.0.21. Repeated strings incur their full cost on every transmission.

| Original/direct | UTF-8 bytes | o200k_base | cl100k_base |
| --- | ---: | ---: | ---: |
| 320 drop transfers | 529,280 | 208,320 | 207,040 |
| 320 cut10 transfers | 543,840 | 213,440 | 212,160 |
| 320 cut10_11 transfers | 545,600 | 215,680 | 214,400 |
| 320 full transfers | 523,520 | 206,400 | 205,120 |
| One R request | 1,388 | 294 | 296 |
| One M request | 1,155 | 238 | 239 |

Compare only modes delivering all 320 exact vectors for the same profile and family. With this wording **full costs least in every eligible comparison**. Shorter fields fail to offset the extra instructions. For R on day 10, full costs 967,680 bytes and drop costs 973,440. Their respective throughputs are 0.33069 and 0.32873 exact vectors per thousand bytes. This result depends on the strings and accounting convention.

## Evidence map

* `cases.jsonl` contains original histories and all expected answers. `requests.json` contains the six exact request suffixes.
* `trials.jsonl` records 7,680 case/rendering/treatment rows with full transfer strings, raw replies, scores and W reconstructions. Join by zero-based case index after reading.
* `classes.json` lists member indexes and sorted target multiplicities per class. `summary.json` gives 48 cells with class counts, bad classes, bound, actual vectors and one incompatible pair for each failure. Follow left and right indexes into cases and trials for both histories, identical bytes and incompatible answers. For W the witness names the lost field.
* `costs.json` records per-string charges. Summary costs include only sufficient cells and report 1,000 × actual exact vectors divided by total cost for each unit separately.
* `complete.json` lists ordinary SHA-256 hashes. Refreshing them cannot repair modified evidence because verification regenerates the entire run.
