from pathlib import Path

from mutagen import File as MutagenFile

from ..config import get_settings
from ..models import AudioFile

FORMATS = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4"}


def sniff(head: bytes, suffix: str) -> bool:
    """Checks the file content agrees with its extension."""
    if suffix == ".wav":
        return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    if suffix == ".m4a":
        return head[4:8] == b"ftyp"
    if suffix == ".mp3":
        return head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0)
    return False


def duration(path: Path) -> float | None:
    try:
        info = MutagenFile(path)
        return round(float(info.info.length), 2) if info is not None else None
    except Exception:
        return None


def resolve(audio: AudioFile) -> Path | None:
    s = get_settings()
    root = (s.data_source_dir if audio.root == "dataset" else s.storage_dir / "uploads").resolve()
    path = (root / audio.path).resolve()
    return path if path.is_relative_to(root) and path.is_file() else None
