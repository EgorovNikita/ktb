"""Encode before receiving any query. Only strings cross the reader boundary."""

from ktb.channels import pack as compact
from ktb.direct.panel import LEGENDS, TASK, need, pack, visible
from ktb.direct.score import decode
from ktb.necessity.wire import aliases, rename
from ktb.represent.formats import CODECS

from .reader import read as read
from .reader import restore as restore

RULES = {
    "drop": "First recorded is null. Use 2025-03-09.",
    "cut10": "First recorded means date <= 2025-03-10. Use March 2025 day 9 if true, 11 if false.",
    "cut10_11": "First recorded codes March 2025 through day 10, day 11, later as 0,1,2. Use days 9,11,12.",
    "full": "Dates intact.",
}
MEMORY = """Use the supplied data only. Answer decision memory for the release query under open local review.
Select matching subject and attribute with effective <= as_of and recorded <= known_at. Among unqualified choices require one unreplaced head and every predecessor visible.
Return JSON with status, decision, body, value, reason, implementation, evidence, decision_source, evidence_source and trace {records,issue}. Copy visible keys and their document keys. Default to nulls, implementation unverified and empty ordered records.
On a broken chain set status and issue to conflict and return. Else set status confirmed, cite head as decision, copy its value, source and append its key to records. Select checks of matching qualifiers targeting the head by greatest (effective,recorded). No maximum means issue absent. Multiple maxima mean issue ambiguous. For a unique maximum cite it as evidence, copy its source and append its key to records. Set implementation observed for true or mismatch for false."""
TASKS = {"release": TASK, "memory": MEMORY}


def encode(history, width, arm, projection):
    names = aliases(history, width)
    data = rename(history, names)
    payload = decode(CODECS[arm].encode(data))
    stamp = data["events"][0]["recorded"]
    if projection != "full":
        code = {
            "drop": None,
            "cut10": stamp <= "2025-03-10",
            "cut10_11": int(stamp > "2025-03-10") + int(stamp > "2025-03-11"),
        }[projection]
        if arm == "direct":
            payload["events"][0]["recorded"] = code
        else:
            payload[3][0][7] = code
    header = f"KTB-009/1 {projection}\n{LEGENDS[arm]}\n{RULES[projection]}\nHistory\n"
    mapping = visible(names, arm)
    need(len(set(mapping.values())) == len(names), "non-bijective labels")
    return header + compact(payload).decode(), mapping


def request(query, profile):
    return f"\nTask\n{profile}\n{TASKS[profile]}\nQuery\n" + pack(query)


# Fixed public alphabet shared for W only. The answer reader never uses it.
ALPHABET = {
    "e0": "445ae899-922d-5873-9d50-79b8430cc01f",
    "e1": "6466c632-551a-52c5-8399-064ec34ce84e",
    "e2": "84885530-cb40-522f-bfcf-30b307821fa8",
    "e3": "84a86fc1-3edd-5a71-87f6-d809ec95a739",
    "d0": "481521b2-bdf0-51ac-b2e6-f6bd57dbdfe2",
    "d1": "6e58761a-734b-5c40-b4fb-f3e75201ebbc",
    "d2": "8a11fb5c-cecb-5399-86da-db9a47d6414f",
    "d3": "aeaad9fa-45e9-5e95-94cf-2d6fc66f060e",
    "d4": "b6697303-0c73-50bf-acbc-ea45a8afe770",
}


def recover(transfer, width, arm):
    """Decode W using only the transmitted string and the public protocol."""
    from ktb.represent.formats import original_id

    data = restore(transfer)
    inverse = {}
    for row in data["events"] + data["documents"]:
        key = row["key"]
        label = original_id(key) if arm == "decimal_ids" else key
        inverse[key] = ALPHABET[label] if width == "short" else label
    return rename(data, inverse)
