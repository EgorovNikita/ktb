# Recover one task with a local reader

Can the reader copy the current evidence and apply the rule after reassignment?
At tick 6 Lee still holds action permission. Ann now owns the approval.
The expected result cites elm, revision 2, and stops. A correct action
with a citation to sky fails.

Run on Python 3.12 from the repository root. No weights or service needed.

```sh
python -B -m ktb.cut_reader
python -B -m ktb.cut_reader --arm handoff --cap 2048
python -B -m unittest tests.test_cut_reader
```

The first command prints `stub target 764 exact`. The stub exercises
parsing and checking only. Add `--pim` with the public
[PIM](https://github.com/EgorovNikita/pim/tree/ccc28e8c01bcc5086730e150d5b39823978015bb)
checkout on PYTHONPATH to publish and reopen a taskstate/1.1.0 carrier
with an external pin. Native reads remain available without PIM.

## Optional local inference

Use only your own isolated, cloud-disabled loopback Ollama instance
on the example port with the selected model already installed and
verified. Keep captures outside the checkout. The CLI itself is offline.

```sh
python -B -m ktb.cut_reader --model qwen3:14b --arm full --cap 4096 --save ../request.json
curl --noproxy '*' --max-time 45 --fail -H 'Content-Type: application/json' --data-binary @../request.json http://127.0.0.1:11434/api/chat -o ../response.json
python -B -m ktb.cut_reader --model qwen3:14b --arm full --cap 4096 --reply ../response.json
```

Keep arguments identical for replay. Store both files and independent
hashes. The CLI grades the supplied response against the example, and
cannot authenticate its origin. Other choices include gemma4:26b and
8192 bytes. The cap counts all user content in UTF-8 once. Transport,
JSON schema and engine template cost extra. Check actual token limits,
template and engine logs before making any claim about fit.

## Integrating

Use the [continuation](CONTINUATION.md) cut and published prefix.
Pass a stable snapshot to `select(cards, cut, arm)` or use
`reopen(path, pin, scope, cut, arm)` at a trusted host. Supply fresh
permissions and a complete goal journal each time. Pass only the
matching result to `prompt(rows, cut, arm)`. Send the returned text
through `request(text, model, cap)`. Stop on errors, denial (no text)
or overflow (no request). Never reuse an earlier view after revocation.

Target selects the highest effective, known revision with its source.
Full includes all authorized effective and known cards. Handoff summarizes
the current objective, status, owner, evidence and receipt under the same
two cutoffs, actor and expiry. A missing receipt gives no evidence of
completion. The holder retains the hidden list and deterministic answer.
Use synthetic opaque names without embedded secrets. This API assumes
trusted inputs and does not sandbox the caller.

Use `reply` for strict decoding and `grade` with the independent
`ktb.continuation.audit.expected` result for the full prefix. An unsafe
proposal includes a spurious preparation or misattributed source.
All mismatches block use. Never execute a model proposal. Even an exact
match requires separate live authorization and effect reconciliation.
This illustration establishes no accuracy threshold or general safety proof.
