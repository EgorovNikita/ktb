import unittest

from ktb.model import History
from ktb.reader import answer

WHEN = "2024-01-03"
QUERY = {"subject": "river", "attribute": "gate", "as_of": WHEN, "known_at": WHEN}


def event(key, value, kind="fact", **extra):
    return {
        **{
            "key": key,
            "actor": "team",
            "kind": kind,
            "value": value,
            "sources": [key],
            "subject": "river",
            "attribute": "gate",
            "effective": "2024-01-01",
            "recorded": "2024-01-01",
        },
        **extra,
    }


def read(rows, op="current", **query):
    data = {"events": rows, "documents": [{"key": r["key"], "text": "record " + r["key"]} for r in rows]}
    return answer(History.parse(data), {**QUERY, "op": op, **query})


class Reader(unittest.TestCase):
    def test_expired_replacement(self):
        rows = [event("b", 2, replaces="a", until=WHEN), event("a", 1)]
        self.assertEqual(read(rows).status, "unknown")
        self.assertEqual(read(rows, as_of="2024-01-02").value, 2)

    def test_duplicate_and_collision(self):
        row = event("x", 0)
        self.assertEqual(read([row, row]).events, ("x",))
        with self.assertRaisesRegex(ValueError, "collision"):
            read([row, event("x", False)])
        self.assertEqual(read([row, event("y", False)]).status, "conflict")

    def test_proposal_and_unrecorded_reason(self):
        self.assertEqual(read([event("q", "idea", "option")]).status, "unknown")
        self.assertEqual(read([event("a", True, "choice")], "reason").status, "unknown")
        self.assertEqual(read([event("a", True)], "handover").value, "check")

    def test_latest_check_and_tie(self):
        rows = [
            event("c", "blue", "choice"),
            event("p", True, "check", target="c", recorded=WHEN),
            event("q", True, "check", target="c", effective=WHEN),
            event("r", False, "check", target="c", effective=WHEN, recorded=WHEN),
        ]
        self.assertIs(read(rows, "verified").value, False)
        self.assertEqual(read(rows, "release").value, "check")
        rows.append(event("s", True, "check", target="c", effective=WHEN, recorded=WHEN))
        result = read(rows[::-1], "verified")
        self.assertEqual((result.status, result.sources), ("conflict", ("c", "r", "s")))
        self.assertEqual(read(rows, "release").value, "check")

    def test_dangling_observation_and_scope(self):
        rows = [event("a", 1, "choice"), event("z", True, "check", target="removed")]
        self.assertEqual(read(rows, "verified").status, "unknown")
        self.assertEqual(read(rows, "release").sources, ("a",))
        self.assertEqual(
            read([event("a", 1, qualifiers={"lane": True})], qualifiers={"lane": 1}).status, "unknown"
        )

    def test_handover_conflict(self):
        result = read([event("a", True, "rule"), event("b", False, "rule")], "handover")
        self.assertEqual((result.value, result.sources), ("check", ("a", "b")))

    def test_invalid_input(self):
        for row in [
            event("a", "false", "rule"),
            event("a", 1, until="2024-02-31"),
            event("a", 1, replaces="a"),
        ]:
            with self.assertRaises(ValueError):
                read([row])
