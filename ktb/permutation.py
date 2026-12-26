"""Reversible renaming in disjoint namespaces, plus duplicate delivery."""

from copy import deepcopy
from dataclasses import dataclass, field, replace
from random import Random


@dataclass
class Names:
    events: dict
    docs: dict

    restoring: bool = False
    additions: dict = field(default_factory=dict)

    def lookup(self, table, key):
        if self.restoring and not isinstance(key, str):
            # Preserve a malformed reference for diagnostics, never intern it as an ID.
            return key
        if self.restoring and key not in table:
            # Reserve every original name, even when its record was lost.
            fresh = key
            occupied = set(table.values())
            while fresh in occupied:
                fresh = "import:" + fresh
            table[key] = fresh
            space = "documents" if table is self.docs else "events"
            self.additions.setdefault(space, {})[key] = fresh
        return table[key]

    def inverse(self):
        return Names({v: k for k, v in self.events.items()}, {v: k for k, v in self.docs.items()}, True)

    def apply(self, data):
        data = deepcopy(data)
        for event in data["events"]:
            for name in ("key", "target", "replaces"):
                if name in event:
                    event[name] = self.lookup(self.events, event[name])
            event["sources"] = [self.lookup(self.docs, s) for s in event["sources"]]
        for doc in data["documents"]:
            doc["key"] = self.lookup(self.docs, doc["key"])
        return data

    def translate(self, answer):
        return replace(
            answer,
            sources=tuple(sorted(self.lookup(self.docs, s) for s in answer.sources)),
            events=tuple(sorted(self.lookup(self.events, k) for k in answer.events)),
        )


def permute(public, seed):
    rng = Random(seed)

    def identifiers(rows):
        return {r["key"]: f"{rng.getrandbits(96):024x}" for r in rows}

    names = Names(identifiers(public["events"]), identifiers(public["documents"]))
    data = names.apply(public)
    data["events"].append(deepcopy(rng.choice(data["events"])))
    rng.shuffle(data["events"])
    rng.shuffle(data["documents"])
    return data, names.inverse()
