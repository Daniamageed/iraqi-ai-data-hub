"""Loads the collected dataset folder into the database. Source files are never modified."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AudioFile, CorpusDocument, DatasetRecord, Transcription, ValidationReport
from ..schemas import RecordData
from . import audio as audio_service
from . import records as record_service
from .text import arabic_tokens, normalize
from .transform import field_for

# Third-party books, code and environments are not part of the collected data.
SKIP_DIRS = {"sources", "iraqi-ai-data-hub", "node_modules", "site-packages", "__pycache__"}
DIALECTS = {
    "Baghdadi": ("baghdad", "البغدادية"), "Moslawi": ("moslawi", "المصلاوية"),
    "Anbari": ("anbari", "الأنبارية"), "Common (near-Fusha)": ("fusha", "الفصيح_الدارج"),
}
SEGMENT_KEYS = ("transcription_segments", "transcript_segments", "transcript", "transcription")


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig", errors="replace")


def load_json(text: str) -> tuple[object, str | None]:
    """Returns (data, problem). Recovers what it can from damaged files."""
    try:
        return json.loads(text), None
    except json.JSONDecodeError:
        pass
    try:  # raw line breaks or tabs inside strings
        return json.loads(text, strict=False), "Unescaped control characters inside strings; read leniently"
    except json.JSONDecodeError as error:
        problem = f"Invalid JSON (line {error.lineno}: {error.msg})"
    decoder = json.JSONDecoder(strict=False)
    start = re.search(r"^\s*[\[{]", text, re.M)
    if start:
        try:  # valid JSON surrounded by pasted chat text
            data, _ = decoder.raw_decode(text[start.start():].lstrip())
            return data, problem + "; recovered the JSON block inside the surrounding text"
        except json.JSONDecodeError:
            pass
    segments = re.search(r'"(?:%s)"\s*:\s*\[' % "|".join(SEGMENT_KEYS), text)
    objects, position = [], 0
    while (position := text.find("{", position)) >= 0:
        try:
            value, end = decoder.raw_decode(text, position)
            objects.append(value)
            position = end
        except json.JSONDecodeError:
            position += 1
    if objects:
        return objects, problem + f"; recovered {len(objects)} complete entries"
    if segments:
        strings = re.findall(r'"((?:[^"\\\n]|\\.)*)"\s*,?\s*$', text[segments.end():], re.M)
        if strings:
            lines = [json.loads(f'"{s}"') for s in strings]
            return {"transcription_segments": lines}, problem + f"; recovered {len(lines)} segments"
    return None, problem + "; nothing could be recovered"


def walk_records(node, path=()):
    """Yields (record, key path, original object) from any nesting."""
    if isinstance(node, list):
        for i, item in enumerate(node):
            yield from walk_records(item, path + (str(i),))
    elif isinstance(node, dict):
        row = {}
        for key, value in node.items():
            field = field_for(key)
            if field and isinstance(value, (str, int)) and str(value).strip():
                row.setdefault(field, str(value).strip())
        if "word" in row:
            yield row, path, node
        else:
            for key, value in node.items():
                yield from walk_records(value, path + (str(key),))


def dialect_from(path: tuple) -> str:
    joined = " ".join(path).lower()
    for name, markers in DIALECTS.items():
        if any(m in joined for m in markers):
            return name
    return "Iraqi Arabic"


def category_from(path: tuple) -> str | None:
    """Keeps a grouping the dataset itself provides, such as parts of speech."""
    for key in reversed(path):
        label = re.sub(r"^(أولا|ثانيا|ثالثا|رابعا|خامسا)[ًا]?_", "", key).replace("_", " ").strip()
        if re.search(r"أسماء|أفعال|ظروف|صفات|حروف وأدوات|أدوات|تعابير|أمثال|أطعمة|حيوانات", label) and "معجم" not in label:
            return label[:120]
    return None


class Importer:
    def __init__(self, db: Session, root: Path):
        self.db, self.root = db, root.resolve()
        self.counts, self.issues = Counter(), []
        self.index = {(r.word_norm, r.meaning_norm): r for r in db.scalars(select(DatasetRecord)).unique()}
        self.hashes = set(db.scalars(select(CorpusDocument.content_hash)))
        self.transcripts = set(db.scalars(select(Transcription.source)))
        self.texts = {hashlib.sha256(t.encode()).hexdigest() for t in db.scalars(select(Transcription.text))}
        self.audio = {a.path: a for a in db.scalars(select(AudioFile).where(AudioFile.root == "dataset"))}

    def issue(self, rel: str, message: str):
        self.issues.append({"file": rel, "message": message})

    def files(self):
        for path in sorted(self.root.rglob("*"), key=lambda p: (-len(p.parts), str(p))):
            parts = path.relative_to(self.root).parts
            if path.is_file() and not any(p in SKIP_DIRS or p.startswith(".") or p == "Lib" for p in parts):
                yield path, "/".join(parts)

    def add_record(self, row: dict, rel: str, location: str, original: dict, path: tuple):
        row = dict(row)
        row.setdefault("dialect", dialect_from(path))
        if category := category_from(path):
            row.setdefault("category", category)
        row["source"] = rel
        try:
            data = RecordData(**row)
        except ValueError as error:
            self.counts["records_rejected"] += 1
            self.issue(rel, f"Record at {location} rejected: {str(error)[:200]}")
            return
        entry = {"file": rel, "location": location, "original": original}
        key = (normalize(data.word), normalize(data.meaning))
        if existing := self.index.get(key):
            if not any(p.get("file") == rel and p.get("location") == location for p in existing.provenance):
                existing.provenance = existing.provenance + [entry]
                self.counts["duplicates_merged"] += 1
                existing.example = existing.example or data.example
                if data.category and not existing.category_id:
                    existing.category_id = record_service.category_id(self.db, data.category)
            return
        record = record_service.apply(self.db, DatasetRecord(provenance=[entry]), data)
        self.db.add(record)
        self.index[key] = record
        self.counts["records_added"] += 1

    def add_audio(self, path: Path, rel: str):
        if rel in self.audio:
            return
        with path.open("rb") as handle:
            head = handle.read(16)
        if not audio_service.sniff(head, path.suffix.lower()):
            self.issue(rel, "Audio content does not match its file extension")
        size = path.stat().st_size
        for other in self.audio.values():
            if other.size_bytes == size and (self.root / other.path).read_bytes() == path.read_bytes():
                self.counts["audio_duplicate"] += 1
                self.issue(rel, f"Identical copy of {other.path}; not imported twice")
                return
        item = AudioFile(title=path.stem.strip(), root="dataset", path=rel, format=path.suffix.lower()[1:],
                         size_bytes=size, duration_seconds=audio_service.duration(path),
                         collection=Path(rel).parent.as_posix())
        self.db.add(item)
        self.db.flush()
        self.audio[rel] = item
        self.counts["audio_added"] += 1

    def match_audio(self, rel: str, declared: str | None) -> str | None:
        """Links only on an unambiguous name match inside the same folder."""
        folder = Path(rel.split("#")[0]).parent.as_posix()
        def key(name: str) -> str:
            return normalize(re.sub(r"\s*\(\d+\)$", "", Path(name).stem.strip())).replace(" ", "")
        for wanted in filter(None, [declared, Path(rel).name]):
            hits = [a.id for p, a in self.audio.items()
                    if Path(p).parent.as_posix() == folder and key(p) == key(wanted)]
            if len(hits) == 1:
                return hits[0]
        return None

    def add_transcript(self, rel: str, data, raw: str) -> bool:
        if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
            data = data[0]
        if isinstance(data, dict) and data and all(Path(k).suffix.lower() in audio_service.FORMATS for k in data):
            return any([self.add_transcript(f"{rel}#{name}" if len(data) > 1 else rel,
                                            {**value, "file_name": name}, raw)
                        for name, value in data.items() if isinstance(value, dict)])
        declared, segments, kind = None, [], "transcript"
        if isinstance(data, dict):
            declared = data.get("file_name") or (data.get("project_info") or {}).get("file_name")
            items = next((data[k] for k in SEGMENT_KEYS if isinstance(data.get(k), list)), None)
        else:
            items = data if data and all(isinstance(x, dict) and "text" in x for x in data) else None
            # Damaged files are recovered as a list of objects; unwrap nested segment lists.
            if items is None:
                items = next((x[k] for x in data if isinstance(x, dict)
                              for k in SEGMENT_KEYS if isinstance(x.get(k), list)), None)
        # A damaged wrapper loses its keys; the recording name can still be read from the text.
        names = set(re.findall(r'"([^"\n]+\.(?:m4a|mp3|wav))"\s*:\s*\{', raw))
        if not declared and len(names) == 1:
            declared = names.pop()
        for item in items or []:
            if isinstance(item, str):
                segments.append({"text": item.strip()})
            elif isinstance(item, dict) and item.get("text"):
                segments.append({k: item[k] for k in ("start", "stop", "speaker", "text") if k in item})
        if segments:
            text = "\n".join(f"{s['speaker']}: {s['text'].strip()}" if s.get("speaker") else s["text"].strip()
                             for s in segments)
        elif isinstance(data, dict):
            # Topic summaries written about a recording are kept, but not called a transcript.
            kind, lines = "notes", []
            def flatten(node, label=""):
                if isinstance(node, dict):
                    for k, v in node.items():
                        flatten(v, k.replace("_", " "))
                elif isinstance(node, list):
                    for v in node:
                        flatten(v, label)
                elif arabic_tokens(str(node)):
                    lines.append(f"{label}: {node}" if label else str(node))
            flatten(data)
            text = "\n".join(lines)
        else:
            return False
        if not text.strip():
            return False
        digest = hashlib.sha256(text.encode()).hexdigest()
        if digest in self.texts and rel not in self.transcripts:
            self.counts["transcripts_duplicate"] += 1
            self.issue(rel, "Same text as an already imported transcript; not imported twice")
            return True
        self.texts.add(digest)
        if rel not in self.transcripts:
            audio_id = self.match_audio(rel, declared)
            self.db.add(Transcription(title=Path(rel).stem.strip(), kind=kind, text=text, segments=segments,
                                      source=rel, original=raw, audio_id=audio_id,
                                      status="draft"))
            self.transcripts.add(rel)
            self.counts["transcripts_added" if kind == "transcript" else "notes_added"] += 1
            if not audio_id:
                self.issue(rel, "No recording matches this file name; link it manually on the Transcriptions page")
        return True

    def add_document(self, rel: str, item: dict):
        lower = {k.lower(): v for k, v in item.items()}
        if "question" in lower:
            kind, title, text = "qa", lower["question"], f"{lower['question']}\n{lower.get('answer') or ''}"
        else:
            kind, title, text = "article", lower.get("title"), lower.get("text") or ""
        if not str(text).strip():
            self.counts["documents_empty"] += 1
            return
        digest = hashlib.sha256(f"{kind}\n{text}".encode()).hexdigest()
        if digest in self.hashes:
            self.counts["documents_duplicate"] += 1
            return
        self.hashes.add(digest)
        self.db.add(CorpusDocument(
            kind=kind, title=title, text=str(text), url=lower.get("url"), source=rel, content_hash=digest,
            word_count=len(arabic_tokens(str(text))),
            meta={k: v for k, v in item.items() if k.lower() not in ("text", "title", "url")},
        ))
        self.counts["documents_added"] += 1

    def import_json(self, path: Path, rel: str):
        raw = read_text(path)
        data, problem = load_json(raw)
        if problem:
            self.issue(rel, problem)
        if data is None:
            return
        found = list(walk_records(data))
        if found:
            for row, keys, original in found:
                self.add_record(row, rel, "/".join(keys), original, keys)
            return
        sample = data[0] if isinstance(data, list) and data and isinstance(data[0], dict) else {}
        lower = {k.lower() for k in sample}
        if "question" in lower or {"title", "text"} <= lower:
            for item in data:
                self.add_document(rel, item)
        elif "latitude" in lower:
            self.issue(rel, "Skipped: geographic data, not language data")
        elif not (isinstance(data, (list, dict)) and self.add_transcript(rel, data, raw)):
            self.issue(rel, "Skipped: structure not recognised")

    def import_xlsx(self, path: Path, rel: str):
        import openpyxl

        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for sheet in book.worksheets:
            header = None
            for number, row in enumerate(sheet.iter_rows(values_only=True), 1):
                cells = ["" if c is None else str(c).strip() for c in row]
                if header is None:
                    fields = [field_for(c) for c in cells]
                    if "word" in fields:
                        header = fields
                    elif number > 6:
                        self.issue(rel, f"Sheet '{sheet.title}' skipped: no header row found")
                        break
                    continue
                item = {f: v for f, v in zip(header, cells) if f and v}
                if "word" in item:
                    self.add_record(item, rel, f"{sheet.title}!{number}", {"cells": cells}, (sheet.title,))
        book.close()

    def run(self) -> ValidationReport:
        files = list(self.files())
        # Recordings first, so transcripts can be linked to them.
        for path, rel in files:
            if path.suffix.lower() in audio_service.FORMATS:
                self.add_audio(path, rel)
        for path, rel in files:
            suffix = path.suffix.lower()
            try:
                if suffix in (".json", ".jsonl"):
                    self.import_json(path, rel)
                elif suffix == ".xlsx" and not path.name.startswith("~$"):
                    self.import_xlsx(path, rel)
                else:
                    continue
                self.counts["files_read"] += 1
                self.db.flush()
            except Exception as error:
                self.db.rollback()
                raise RuntimeError(f"Import stopped at {rel}: {error}") from error
        report = ValidationReport(kind="import", summary=dict(self.counts), issues=self.issues)
        self.db.add(report)
        self.db.commit()
        return report
