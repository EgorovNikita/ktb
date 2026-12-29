# Recheck an approval after a Git change

Run in a trusted checkout using Python 3.12 and Git with SHA-1 support.

```sh
python -B -m ktb.basis
python -B -m unittest tests.test_basis
```

The [example](ktb/basis/demo.py) copies the cut reader and its Python
dependencies to a temporary repository. No existing Git history, network,
model or PIM installation is needed. The first test checks the winning
revision. The second commit adds a test for revocation of its source.
Read the five JSON lines in order. All retain the same approved task,
owner, citation and `next=prepare`.

| Event | Observation | Step |
|---|---|---|
| tested | H0 passes the test and has a synthetic review | stage |
| edited | H0 still names HEAD but the test changed | stop |
| committed | The old test and review refer to H0 | test |
| retested | The new test passes on H1, the review still names H0 | review |
| synthetic-review | Both match H1 | stage |

The demo checks the working tree before and after each real test. Only
this fresh, single-writer repository with default index semantics and
no external inputs is covered. The review, policy and issuer identities
are fictional. Reuse the observation method only within that boundary.

## Compare a second implementation

Optionally put the public [PIM checkout](https://github.com/EgorovNikita/pim/tree/f2db574f0d39ceaacafce2935e0347a1e1c4291b)
on PYTHONPATH with its dependencies. Run `python -B -m ktb.basis --pim`.
The holder publishes a Task Memory file and launches a fresh local
[PIM reader](ktb/basis/peer.py) at each observation. It supplies the
trusted history pin, current cut, observed state, issuer policy and
detached checks over private local IPC. PIM reopens the file and checks
the KTB assertions. KTB verifies the returned PIM encoding and independently
recomputes the answer and step. Any disagreement fails the example.
The child belongs to the trusted holder. Never expose this IPC as an
endpoint for untrusted requests.

## Trusted holder API

Call `ktb.basis.assess(history, pin, scope, cut, state, trust, evidence)`.
Keep the inputs stable. Authenticate the holder, repository, issuer
identities, test subject, outcome and pins independently at each read.

* Use one [continuation](CONTINUATION.md) cut with complete current
  rights and goal journal. Supply the entire taskstate/1.1.0 history
  (profile, scope, records, up to 4096 cards) and the independently
  retained `identity(history)`. It hashes the canonical JSON without LF.
  Scope has space, project and task. Use opaque short names with no
  embedded text or credentials. Never serve the history or pins to a reader.
* The highest revision satisfying both cutoffs wins. Denial including
  a hidden value on that card has no fallback. Pending means reconcile
  and done stops repetition. Only prepare reaches the version check.
  A past cut describes that cut alone.
* State has project, head, tree and a Boolean clean flag. Require a
  trusted, current observation of HEAD, root tree and all relevant
  staged, unstaged, untracked and external changes. Stop on uncertainty.
  Trust maps test and review to distinct current issuer names. The
  reviewer must be independent of the owner, including aliases.
* Use one specified test and one review per task. Supply zero to two
  (bytes, SHA-256 pin) tuples in a list. Each kind may appear once.
  At issuance `encode(record)` validates a detached assertion and returns
  sorted compact ASCII JSON with one LF. Pin **all** those bytes.
  [The full schema](https://github.com/EgorovNikita/pim/blob/f2db574f0d39ceaacafce2935e0347a1e1c4291b/docs/BASIS.md)
  is shared. An example record is

```python
dict(profile="task.basis/1.0.0", history=pin, scope=scope, card=winner,
     head=state["head"], tree=state["tree"], kind="test",
     issuer="runner", passed=True, at=4, until=8)
```

Use the entire winning card and nonzero lowercase hex commit and tree
IDs of length 40. Only passed checks from visible trusted issuers on
the clean version within `at <= now < until` count. Refresh pins after
any change of subject, procedure or decision. Stop on ValueError.
The result contains the old answer, step and an explanation of the
first unmet requirement. Even stage only means local readiness.
Recheck live policy, evidence and effect status before any action.
No write authority, authentication, atomicity or concurrency guarantee
follows from a digest or this replay.

For **synthetic fixtures only**, `calibrate(case)` takes id, history, cut
and git (head, checked, reviewed). A missing check or review is null.
Matching commit IDs stand for successful checks by assumption. This
shortcut tests decision order and cannot qualify real evidence.
