"""Resume experiment v1. A family exists before its eight related histories."""

from hashlib import sha256

SPLITS = {"dev": 8, "control": 48}
MODES = ("cold", "warm", "restore")
BUDGETS = (1024, 4096, 16384)
METHODS = ("full", "handoff", "target", "latest")
ARMS = [(method, budget, mode) for mode in MODES
        for method, budget in [(m, b) for b in BUDGETS for m in METHODS] + [("full", None)]]


def label(method, budget, mode):
    return f"{mode}/{budget or 'open'}/{method}"


def digest(key):
    return sha256(key.encode()).hexdigest()


def family(split, number, secret):
    origin = digest(f"resume/1/{split}/{number}")
    salt = bytes.fromhex(origin)
    draw = bytes.fromhex(digest(secret + origin))
    length = (1, 3, 10, 21, 33, 72, 120, 144)[number % 8] + salt[0] % 2
    tail = (1, 2, 4, 6)[(number + number // 8) % 4]
    tick = 4 + salt[1]
    actor, other, goal = ("id" + digest(k + origin)[:10] for k in ("actor", "other", "goal"))

    def card(rev, stage, since, seen, owner=actor, task=goal, branch=""):
        return dict(rev=rev, stage=stage, goal=task, owner=owner, since=since, seen=seen,
                    source="id" + digest(origin + str(rev) + branch)[:10])

    prefix = []
    for i in range(length):
        when = tick + 3 * i
        prefix.append(card(i + 1, ("proposed", "approved", "cancelled")[salt[i % 32] % 3],
                           when, when + 1, other, "id" + digest(f"{origin}/old/{i}")[:10]))
    base = tick + length * 3
    r = length + 1
    # Newest versions are common across twins. Some take effect after registration.
    successor = "id" + digest("successor" + origin)[:10]
    suffix = [card(r + 2 + i, "approved" if i == tail - 1 else "proposed",
                   base + 40 + 4*i, base + 32 + 4*i, other, successor) for i in range(tail)]
    now = base + 40 + 4 * tail
    for v in range(8):
        stage = ("executed", "cancelled", "approved", "proposed")[v // 2]
        first = card(r, "approved", base, base + 1)
        second = card(r + 1, stage, base + 5, base + 20, other if v // 2 == 2 else actor,
                      branch=f"/{v}")
        # A lower revision may arrive after its replacement.
        if salt[2] % 2:
            first["seen"], second["seen"] = base + 21, base + 2
        cards = sorted(prefix + [first, second] + suffix, key=lambda x: x["seen"])

        def question(day, known, who=actor, read=True, act=True, outcome=None):
            return dict(as_of=day, known_at=known, actor=who, read=read, act=act,
                        journal={goal: outcome} if outcome else {})

        day = base + 5 + draw[0] % 8
        later = base + 22 + draw[1] % 9
        questions = [
            question(day, base + 12 + draw[2] % 8),
            question(day, later, (actor, other)[draw[3] % 2]),
            question(base + draw[4] % 5, later, outcome=("pending", "done")[draw[5] % 2]),
            question(day, later, read=False, act=False),
            question(now, now + draw[6] % 8, (actor, other)[draw[7] % 2], act=bool(draw[8] % 2)),
            question(tick + 3 * (draw[9] % (length + 1) - 1), now, act=False),
        ]
        yield dict(family=number, variant=v, cards=cards, questions=questions)


def cases(split, secret):
    for number in range(SPLITS[split]):
        yield from family(split, number, secret)
