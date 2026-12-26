# Public representation results

**Decimal identifiers traded more bytes for fewer inline tokens on development. Gzip changed the direction of the token effect.** The stock and safe readers received the same reconstructed history for all 13 reversible profiles. They recovered the direct decisions and evidence on every eligible packet. The comparisons below concern representation size, with no direct model execution.

## One matched comparison

Development has 128 packets and 256 questions per seed. The table counts complete inline strings with o200k_base, including instructions and queries. The change column compares the two ID encodings with compression held fixed.

Seed | Compression | Positional | Decimal IDs | Change | Smaller / tied / larger
---|---|---:|---:|---:|---:
416005 | None | 259,088 | 221,478 | −14.52% | 128 / 0 / 0
416006 | None | 261,915 | 223,653 | −14.61% | 128 / 0 / 0
416005 | gzip 6 | 204,639 | 209,868 | +2.56% | 2 / 0 / 126
416006 | gzip 6 | 206,359 | 211,849 | +2.66% | 6 / 0 / 122

At 416005, switching only identifiers increased raw bytes from 492,619 to 510,082. Payload tokens fell 18.02% for o200k_base and 18.12% for cl100k_base. Development block 20 alone grew from 3,311 to 3,430 bytes while o200k_base payload fell from 1,555 to 1,271. After software decoding all lossless profiles have the same estimated 408,937 assisted tokens. On the ten labelled histories the decimal legend and literals instead cost 338 additional inline tokens. The savings depend on the input and the receiving path.

## What disappears

Balanced panel, stock reader, 416005. False grants are part of the ungrounded count.

Projection | Intact histories | Exact | Supported | Mandatory proofs | Both supported | Retained | False | Ungrounded
---|---:|---:|---:|---:|---:|---:|---:|---:
Direct | 160/160 | 320/320 | 320/320 | 256/256 | 160/160 | 32/32 | 0 | 0
Remove options | 0/160 | 320/320 | 320/320 | 256/256 | 160/160 | 32/32 | 0 | 0
Blank text | 0/160 | 320/320 | 64/320 | 0/256 | 0/160 | 0/32 | 0 | 32
Newest half | 0/160 | 196/320 | 166/320 | 102/256 | 26/160 | 14/32 | 4 | 4

In block 99 the newest-half rule removes a conflicting rule and permits a false grant. The separate option lookup recovers 2/2 on direct and 0/2 after deletion, where one visible packet serves both queries. In the masked control a fixed check reply scores 1/2 exact on a switch and 2/2 on a stable pair. Neither has a supported answer. Both proof swaps fail for each pair.

## Transfer within public templates

The second seed retains 128 development pairs and 64 intervention pairs. No strict reversal occurred in supported-answer ordering for either reader. On fields, the newest half improved from 20/128 to 29/128 supported stock answers. Seven strict cost reversals occurred, counting wire and text separately. Each delta below subtracts the second profile from the first.

Panel | Measure | First minus second | 416005 | 416006
---|---|---|---:|---:
Development | Wire bytes | Header rows − newest 75% | +86 | −2,053
Development | Text bytes | Header rows − newest 75% | +86 | −2,053
Fields | Wire bytes | gzip 1 − newest 25% | −651 | +463
Fields | cl100k inline | Positional − positional gzip 6 | +1,446 | −749
Fields | o200k inline | Decimal gzip 6 − gzip 1 | −787 | +135
Fields | o200k inline | Decimal gzip 6 − positional | −523 | +1,740
Fields | cl100k payload | Decimal gzip 6 − positional | −1,850 | +134

## Reproduction record

The public measurement at Git revision `c495e37c0fa6024bbda68759814a90322150f987` ran from a clean Windows clone with CPython 3.12.6, zlib 1.3.1, portable-memory 0.5.0, msgpack 1.2.4, Node 24.15.0 and js-tiktoken 1.0.21. Both reports passed reconstruction. The [commands](README.md) regenerate packet rows. Plan identities include the checkout revision, so later commits change plan digests.

Artifact | Rows | SHA-256
---|---:|---
Pilot projection, 17 profiles | 7,157 | `ecff397eadaa0acbae377654d1e05f600a567b27b23c427cdb366362c89241af`
416005, 19 profiles | 7,999 | `43db57b23e88c93c635a6328ebfda6e9e479196c5cb981d02665efa03799f96e`
416006, 19 profiles | 4,712 | `ffda6471e9549c5dd999cc86a265c488cf242c25adbf81772116bb768f07205c`

An initial recount surfaced column order differences in the CSV writer. The exporter now orders columns deterministically. Each test of the six original corruptions reached the relevant arithmetic or Markdown check before historical identity checks. The original validator accepted all six. The corrected validator rejected all six while accepting 1,584 public groups and 2,016 groups in each of three simulations and one locally retained historical aggregate. No private report is distributed. No private draw was performed.

The independent review also challenged a relabelled simulation and a one-sided success in a masked stable pair. External acceptance now requires the pinned private artifact for any private claim. A stable pair with an identical observation must match on both sides or neither. Both findings have regression tests. In-process writer consistency is a separate check and confers no independent certification.

These results describe synthetic tasks with familiar templates and related symbolic readers. Real data, direct model reading, billed cost, latency and throughput remain unmeasured.
