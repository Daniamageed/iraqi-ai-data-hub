import csv
import io
from pathlib import Path

from fastapi import HTTPException, UploadFile

TEXT_LIMIT = 10 * 1024 * 1024


def read_tabular(file: UploadFile, allowed: set[str]) -> str:
    """Validates an uploaded data file and returns it as text the parser understands."""
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in allowed:
        raise HTTPException(415, f"Allowed file types: {', '.join(sorted(allowed))}")
    raw = file.file.read(TEXT_LIMIT + 1)
    if len(raw) > TEXT_LIMIT:
        raise HTTPException(413, "File is larger than 10 MB")
    if suffix == ".xlsx":
        import openpyxl

        try:
            book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            out = io.StringIO()
            csv.writer(out, delimiter="\t", lineterminator="\n").writerows(
                ["" if c is None else str(c) for c in r] for r in book.active.iter_rows(values_only=True)
            )
        except Exception:
            raise HTTPException(422, "This is not a readable Excel file")
        return out.getvalue()
    try:
        return raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "Save the file as UTF-8 and upload it again")
