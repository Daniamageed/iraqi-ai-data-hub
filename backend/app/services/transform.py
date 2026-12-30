"""Turns unstructured input into candidate records without any AI service.

It only copies what is literally in the input; anything absent stays null.
"""
import csv
import io
import json
import re

from .text import ARABIC

FIELD_NAMES = {
    "word": ["word", "term", "المفردة", "الكلمة", "المفردة العراقية", "المفردة التراثية", "العبارة"],
    "meaning": ["meaning", "definition", "المعنى", "المعنى بالفصحى", "المعنى العام والتفسير",
                "الشرح والمعنى الدقيق في المعجم", "الشرح"],
    "example": ["example", "sentence", "context", "المثال", "الجملة", "الجملة التوضيحية",
                "التوظيف في جملة عراقية دارجة", "مثال جملة أولى كاملة"],
    "category": ["category", "type", "التصنيف", "الفئة", "النوع"],
    "dialect": ["dialect", "اللهجة"],
    "source": ["source", "المصدر"],
}


def field_for(header: str) -> str | None:
    h = re.sub(r"\s+", " ", re.sub(r"\(.*?\)", "", str(header)).replace("_", " ")).strip().lower()
    for field, names in FIELD_NAMES.items():
        if h in names:
            return field
    return None


def map_row(row: dict) -> dict | None:
    out = {}
    for key, value in row.items():
        field = field_for(key)
        if field and value not in (None, ""):
            out[field] = str(value).strip()
    return out if "word" in out else None


def _from_json(text: str):
    stripped = text.strip()
    if not stripped or stripped[0] not in "[{":
        return None
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError as error:
        try:  # JSONL
            data = [json.loads(line) for line in stripped.splitlines() if line.strip()]
        except json.JSONDecodeError:
            raise ValueError(f"Invalid JSON at line {error.lineno}, column {error.colno}: {error.msg}")
    if isinstance(data, dict):
        data = data.get("records", [data])
    if not isinstance(data, list):
        raise ValueError("JSON must be a record, a list of records, or {\"records\": [...]}")
    return data


def _table(lines: list[str]) -> list[list[str]] | None:
    if len(lines) < 2:
        return None
    if all("|" in line for line in lines[:2]):
        rows = [[c.strip() for c in line.strip().strip("|").split("|")] for line in lines if "|" in line]
        return [r for r in rows if not all(re.fullmatch(r":?-{2,}:?", c or "--") for c in r)]
    for delimiter in ("\t", ",", ";"):
        if delimiter in lines[0] and sum(field_for(c) is not None for c in lines[0].split(delimiter)) >= 2:
            return [[c.strip() for c in r] for r in csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)]
    return None


# "X معناها Y", "X يعني Y", "X = Y", "X means Y", "X: Y"
_PAIR = re.compile(
    r"^\s*(?:و\s+)?(?P<word>[^=:\-–—]{1,80}?)\s*"
    r"(?:\s(?:معناها|معناه|تعني|يعني|بمعنى|means)\s|=|:|\s[-–—]\s)\s*(?P<meaning>.+?)\s*$"
)
_ENGLISH_CONTEXT = re.compile(
    r"(?P<context>[^.\n]*\bIraqi (?:Arabic )?(?:word|expression|phrase) [\"'«]?(?P<word>[\u0621-\u06d3 ]+?)[\"'»]?\s+"
    r"(?:is (?:commonly |often |usually )?(?:used )?(?:to )?(?:refer(?:s)? to|mean(?:s)?)|means|refers to)\s+"
    r"[\"']?(?P<meaning>[^.\"'\n]+)[\"']?[^.\n]*\.?)", re.I,
)


def parse(text: str) -> tuple[list[dict], list[str]]:
    """Returns (records, errors)."""
    try:
        data = _from_json(text)
    except ValueError as error:
        return [], [str(error)]
    if data is not None:
        records, errors = [], []
        for i, item in enumerate(data, 1):
            row = map_row(item) if isinstance(item, dict) else None
            records.append(row) if row else errors.append(f"Item {i}: no word field found")
        return records, errors

    lines = [line for line in text.splitlines() if line.strip()]
    rows = _table(lines)
    if rows:
        header = [field_for(c) for c in rows[0]]
        if "word" not in header:
            return [], ["Table detected but no 'Word' / 'المفردة' column was found"]
        records, errors = [], []
        for i, row in enumerate(rows[1:], 2):
            item = {f: v for f, v in zip(header, row) if f and v}
            records.append(item) if "word" in item else errors.append(f"Row {i}: empty word")
        return records, errors

    records = [
        {"word": m["word"].strip(), "meaning": m["meaning"].strip(), "dialect": "Iraqi Arabic",
         "example": m["context"].strip()}
        for m in _ENGLISH_CONTEXT.finditer(text)
    ]
    rest = _ENGLISH_CONTEXT.sub("", text)
    errors = []
    for line in rest.splitlines():
        # A comma separates pairs only when each side looks like a pair of its own.
        parts = [p for p in re.split(r"[،,;؛]", line) if p.strip()]
        if not all(_PAIR.match(p) for p in parts):
            parts = [line]
        for part in parts:
            part = part.strip().rstrip(".")
            if not part:
                continue
            match = _PAIR.match(part)
            word = match["word"].strip(" \"'«»*•.0123456789)") if match else ""
            if match and ARABIC.search(word) and len(word.split()) <= 6:
                records.append({"word": word, "meaning": match["meaning"].strip(" \"'«»")})
            else:
                errors.append(f"Could not extract a word–meaning pair from: {part[:120]}")
    return records, errors


def to_jsonl(records: list[dict]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)


def to_csv(records: list[dict]) -> str:
    columns = ["id", "word", "meaning", "dialect", "category", "example", "source", "created_at"]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for record in records:
        # Stop spreadsheet programs from running a cell as a formula.
        writer.writerow({k: "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v for k, v in record.items()})
    return out.getvalue()
