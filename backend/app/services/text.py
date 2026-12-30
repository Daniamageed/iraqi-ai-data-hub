import re
import unicodedata

_MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_SPACE = re.compile(r"\s+")
ARABIC = re.compile(r"[\u0621-\u064a\u0671-\u06d3]")


def normalize(text: str | None) -> str:
    """Comparison form only; stored text is never altered by this."""
    if not text:
        return ""
    text = _MARKS.sub("", unicodedata.normalize("NFKC", text))
    text = re.sub("[أإآٱ]", "ا", text).replace("ى", "ي")
    return _SPACE.sub(" ", text).strip(" .،؛:!?؟\"'«»()[]-").lower()


def clean(text: str | None) -> str | None:
    """Light cleaning for exports: tatweel, control characters and extra spaces."""
    if text is None:
        return None
    text = text.replace("\u0640", "")
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf") or c in "\u200c\u200d")
    return _SPACE.sub(" ", text).strip() or None


def arabic_tokens(text: str | None) -> list[str]:
    return re.findall(r"[\u0621-\u065f\u0670-\u06d3\u0640]+", text or "")
