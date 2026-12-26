"""KTB-006 packet formats. Functions receive a history only. No question or expected result."""

import base64
import gzip
import json
import re
import uuid
import zlib
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, timedelta
from functools import partial

import msgpack

from ktb.channels import Indexed, pack
from ktb.model import History, canonical

REQUIRED = (
    "key",
    "actor",
    "subject",
    "attribute",
    "kind",
    "value",
    "effective",
    "recorded",
    "sources",
)
DOC = ("key", "text")
REFERENCE = ("target", "replaces")


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def compact_fields(data, days=False):
    header = list(REQUIRED) + ["extra"]
    rows = []
    epoch = min((e["effective"] for e in data["events"]), default="1970-01-01")
    start = date.fromisoformat(epoch)
    for event in data["events"]:
        row = {**event}
        if days:
            for field in ("effective", "recorded", "until"):
                if field in row:
                    row[field] = (date.fromisoformat(row[field]) - start).days
        rows.append([row[k] for k in REQUIRED] + [{k: v for k, v in row.items() if k not in REQUIRED}])
    if days:
        header[6:8] = ["effectiveDay", "recordedDay"]
        for r in rows:
            if "until" in r[-1]:
                r[-1]["untilDay"] = r[-1].pop("until")
    data_out = {
        "events": [header, *rows],
        "documents": [list(DOC), *[[d[k] for k in DOC] for d in data["documents"]]],
    }
    if days:
        data_out["dayZero"] = epoch
    return data_out


def combine(rows, docs, start=None):
    records = []
    for cells in rows:
        fields = dict(zip(REQUIRED, cells[:-1], strict=True))
        extra = dict(cells[-1])
        need(not (fields.keys() & extra.keys()), "repeated field")
        if start is not None:
            if "untilDay" in extra:
                extra["until"] = extra.pop("untilDay")
            for obj, k in ((fields, "effective"), (fields, "recorded"), (extra, "until")):
                if k in obj:
                    need(type(obj[k]) is int, "day must be integer")
                    obj[k] = (start + timedelta(days=obj[k])).isoformat()
        records.append(fields | extra)
    return {"events": records, "documents": [dict(zip(DOC, d, strict=True)) for d in docs]}


def from_rows(blob):
    obj = json.loads(blob)
    return combine(
        obj["events"][1:],
        obj["documents"][1:],
        date.fromisoformat(obj["dayZero"]) if "dayZero" in obj else None,
    )


def tabular(data):
    a = compact_fields(data)
    lines = []
    for k in ("events", "documents"):
        lines.append(k)
        lines.extend("\t".join(pack(v).decode() for v in row) for row in a[k])
    return "\n".join(lines).encode()


def read_tabular(blob):
    text = blob.decode().split("\n")
    split = text.index("documents")

    def cells(lines):
        return [[json.loads(c) for c in row.split("\t")] for row in lines]

    return combine(cells(text[2:split]), cells(text[split + 2 :]))


def positional(data):
    a = compact_fields(data, True)
    _, *rows = a["events"]
    _, *docs = a["documents"]
    # Preserve real identifiers. Short references are local to the current packet.
    names = list(dict.fromkeys(r[c] for r in rows for c in (1, 2, 3, 4)))
    pos = {name: i for i, name in enumerate(names)}
    doc_id = {d[0]: i for i, d in enumerate(docs)}
    event_id = {r[0]: i for i, r in enumerate(rows)}
    for row in rows:
        row[1:5] = [pos[x] for x in row[1:5]]
        row[8] = [doc_id.get(k, k) for k in row[8]]
        for k in REFERENCE:
            if k in row[-1]:
                row[-1][k] = event_id.get(row[-1][k], row[-1][k])
    return pack([a["dayZero"], names, docs, rows])


def read_positional(blob):
    epoch, names, docs, rows = json.loads(blob)

    def ref(key, values):
        if type(key) is str:
            return key
        need(type(key) is int and 0 <= key < len(values), "invalid reference")
        return values[key][0]

    for row in rows:
        need(all(type(i) is int and 0 <= i < len(names) for i in row[1:5]), "bad dictionary index")
        row[1:5] = [names[i] for i in row[1:5]]
        row[8] = [ref(k, docs) for k in row[8]]
        for k in REFERENCE:
            if k in row[-1]:
                row[-1][k] = ref(row[-1][k], rows)
    return combine(rows, docs, date.fromisoformat(epoch))


def digit_id(key):
    if re.fullmatch("[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}", key):
        return "U" + str(uuid.UUID(key).int)
    if re.fullmatch("[a-f0-9]{24}", key):
        return "H" + str(int(key, 16))
    return "L" + key


def original_id(code):
    if code.startswith("L"):
        value = code[1:]
    elif code.startswith("U"):
        value = str(uuid.UUID(int=int(code[1:])))
    elif code.startswith("H"):
        value = format(int(code[1:]), "024x")
    else:
        raise ValueError("untyped identifier")
    need(digit_id(value) == code, "noncanonical identifier")
    return value


def change_keys(blob, convert):
    matrix = json.loads(blob)
    for records in matrix[2:]:
        for record in records:
            record[0] = convert(record[0])
    return pack(matrix)


def project(data, mode):
    result = deepcopy(data)
    rows = result["events"]
    if mode == "blank_text":
        for doc in result["documents"]:
            doc["text"] = ""
    elif mode == "no_links":
        for row in rows:
            for k in REFERENCE:
                row.pop(k, None)
    elif mode == "no_options" or mode.startswith("recent_"):
        if mode == "no_options":
            kept = [e for e in rows if e["kind"] != "option"]
        else:
            pc = int(mode.split("_")[1])
            n = (len(rows) * pc + 99) // 100
            ids = {
                r["key"] for r in sorted(rows, key=lambda r: (r["recorded"], r["key"]), reverse=True)[:n]
            }
            kept = [e for e in rows if e["key"] in ids]
        result["events"] = kept
        links = {k for r in kept for k in r["sources"]}
        result["documents"] = [d for d in result["documents"] if d["key"] in links]
    else:
        raise ValueError(mode)
    return result


@dataclass(frozen=True)
class Codec:
    encode: object
    decode: object
    legend: str
    binary: bool = False
    lossy: bool = False

    def receive(self, text):
        need(len(text) <= 2 * LIMIT, "rendered packet too large")
        try:
            raw = base64.b64decode(text, validate=True) if self.binary else text.encode()
            need(len(raw) <= LIMIT, "packet too large")
            if self.binary:
                need(base64.b64encode(raw).decode() == text, "noncanonical Base64")
            obj = self.decode(raw)
            validate(obj)
            # Round-trip the received object alone to bind headers, order, types,
            # local dictionaries and references. A lossy projection runs only once.
            need(
                (pack(obj) if self.lossy else self.encode(obj)) == raw,
                "noncanonical or malformed packet",
            )
            return obj
        except (
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            OverflowError,
            zlib.error,
            RecursionError,
        ) as e:
            raise ValueError(f"invalid packet: {e}") from e

    def send(self, data):
        validate(data)
        blob = self.encode(data)
        text = base64.b64encode(blob) if self.binary else blob
        decoded = self.receive(text.decode())
        if not self.lossy:
            need(canonical(decoded) == canonical(data), "round trip failed")
        return blob, text.decode(), decoded


DIRECT = "JSON with events and documents."
ROWS = "First row gives columns. Merge extra into each event."
DAYS = ROWS + " Day fields are signed day offsets from dayZero. Drop the Day suffix."
POS = (
    "JSON [dayZero,names,documents,events]. Documents are [key,text]. Events are "
    "[key,actor,subject,attribute,kind,value,effectiveDay,recordedDay,sources,extra]. "
    "Use zero-based indices for actor through kind into names, sources into documents "
    "and numeric target or replaces into events. Preserve literal string references. "
    + DAYS.replace(ROWS, "").strip()
    + " Merge extra into each event."
)
CODECS = {
    "direct": Codec(pack, json.loads, DIRECT),
    "indexed": Codec(
        Indexed.encode,
        Indexed.decode,
        "Catalog rows are [key,text]. Node cells are [index,value] for columns "
        + ",".join(Indexed.columns)
        + ". Edges are [node,catalog] source links. Indices start at zero.",
    ),
    "tsv": Codec(
        tabular,
        read_tabular,
        "Tab-separated rows of JSON cells under events and documents. " + ROWS,
    ),
    "header_rows": Codec(lambda x: pack(compact_fields(x)), from_rows, ROWS),
    "day_rows": Codec(lambda x: pack(compact_fields(x, True)), from_rows, DAYS),
    "positional": Codec(positional, read_positional, POS),
    "decimal_ids": Codec(
        lambda x: change_keys(positional(x), digit_id),
        lambda b: read_positional(change_keys(b, original_id)),
        POS
        + " Read key strings U and H as decimal integers. Restore U as a lowercase UUID and H as 24 lowercase hex digits. Strip L on literal keys.",
    ),
    "msgpack": Codec(
        lambda x: msgpack.packb(x, use_bin_type=True),
        lambda x: msgpack.unpackb(x, raw=False),
        "Decode standard Base64 and unpack MessagePack.",
        True,
    ),
}


LIMIT = 2**20


def validate(data):
    need(set(data) == {"events", "documents"}, "history schema")
    for group, required in (("events", REQUIRED), ("documents", DOC)):
        rows = data[group]
        need(
            type(rows) is list and all(set(required) <= r.keys() for r in rows), "missing record fields"
        )
        need(len({r["key"] for r in rows}) == len(rows), "duplicate record")
    History.parse(data)
    need(len(canonical(data).encode()) <= LIMIT, "decoded history too large")


def compressed(blob, level):
    # Fix MTIME and OS for cross-platform compatibility with the Unix pilot.
    wire = gzip.compress(blob, compresslevel=level, mtime=0)
    return wire[:9] + bytes([3]) + wire[10:]


def inflate(wire):
    need(len(wire) >= 18 and int.from_bytes(wire[-4:], "little") <= LIMIT, "declared expansion limit")
    decoder = zlib.decompressobj(31)
    raw = decoder.decompress(wire, LIMIT + 1)
    need(
        len(raw) <= LIMIT and decoder.eof and not decoder.unused_data,
        "gzip expansion, truncation or trailing bytes",
    )
    return raw


def compress(data, level):
    return compressed(pack(data), level)


for level in (1, 6, 9):
    CODECS["gzip_" + str(level)] = Codec(
        partial(compress, level=level),
        lambda b: json.loads(inflate(b)),
        "Decode standard Base64 and decompress gzip. " + DIRECT,
        True,
    )
for mode in ("blank_text", "no_options", "no_links", "recent_75", "recent_50", "recent_25"):
    CODECS[mode] = Codec(lambda obj, m=mode: pack(project(obj, m)), json.loads, DIRECT, lossy=True)

PILOT = tuple(CODECS)
for name in ("positional", "decimal_ids"):
    base = CODECS[name]
    CODECS[name + "_gzip_6"] = Codec(
        lambda obj, fmt=base: compressed(fmt.encode(obj), 6),
        lambda blob, fmt=base: fmt.decode(inflate(blob)),
        "Decode standard Base64 and decompress gzip. " + base.legend,
        True,
    )
