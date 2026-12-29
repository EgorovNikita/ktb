"""One family per independent seed, with eight related continuations."""

from random import Random


def family(seed, length):
    """Yield operator inputs. Only the operator can see the future."""
    if length not in (8, 32, 128, 512):
        raise ValueError("unsupported length")
    rng = Random(seed)

    def label():
        return f"x{rng.getrandbits(64):016x}"

    actor, peer, goal, successor = (label() for _ in range(4))
    t = rng.randrange(100, 1000)
    # Higher revisions can be present without displacing today's plan.
    head = rng.randrange(2, length - 2)
    due = t + rng.randint(8, 12)
    start = t + rng.randint(2, 4)
    change = due + rng.randint(3, 6)
    initial = dict(rev=head, stage="approved", goal=goal, owner=actor, source=label(),
                   since=t - rng.randrange(5), seen=t - rng.randrange(5))
    old = []
    for r in range(1, length + 1):
        if head <= r <= head + 2:
            continue
        since = rng.randrange(t) if r < head else change + rng.randint(20, 200)
        old.append(dict(rev=r, since=since, seen=rng.randrange(change + 1),
                        stage=rng.choice(["approved", "proposed", "cancelled", "executed"]),
                        goal=label(), owner=rng.choice([actor, peer]), source=label()))
    rng.shuffle(old)
    masks = list(range(8))
    rng.shuffle(masks)
    arrival = rng.randint(due + 1, change)
    expiry = rng.choice([due, change, change + 10])
    historical = t - rng.randint(0, 7)
    for branch in masks:
        cancel = dict(initial, rev=head + 1, source=label(), stage="cancelled",
                      seen=start, since=due)
        final = dict(initial, rev=head + 2, source=label(), since=due + 1, seen=arrival,
                     goal=successor if branch < 6 else goal, owner=peer if branch % 2 else actor,
                     stage=("approved", "approved", "proposed", "executed")[branch // 2])
        cards = sorted([*old, initial, cancel, final], key=lambda c: c["seen"])

        def query(now, **kw):
            q = dict(now=now, until=change + 20, as_of=now, known_at=now,
                     actor=actor, read=True, act=True, hidden=[], journal={})
            q.update(kw)
            return q

        # The simulated receipt belongs to a successful initial preparation.
        pending = {goal: "pending"} if branch in (4, 6, 7) else {}
        settled = {goal: "done"} if branch in (4, 7) else pending
        history = historical if branch % 2 else due + 1
        queries = [
            query(t),
            query(start + 1, journal=pending, act=branch != 3),
            query(due, journal=pending, read=branch != 1),
            query(change, journal=pending, until=expiry, actor=peer if branch == 1 else actor),
            query(change + 1, as_of=history, known_at=due if branch % 2 == 0 else t,
                  act=False, journal=settled),
            query(change + 2, journal=settled, hidden=[final["source"]] if branch == 2 else [],
                  actor=peer if branch == 3 else actor),
        ]
        yield dict(length=length, cards=cards, queries=queries)
