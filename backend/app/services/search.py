"""Semantic search with sentence-transformers + FAISS, with a keyword fallback."""
import threading

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import DatasetRecord
from .text import normalize

_lock = threading.Lock()
_cache: dict = {}
_encoder = None
_error: str | None = None


def set_encoder(encoder) -> None:
    """Plug in another embedding model: any callable list[str] -> normalized float32 matrix."""
    global _encoder, _error
    _encoder, _error = encoder, None
    _cache.clear()


def encoder():
    global _encoder, _error
    if _encoder or _error:
        return _encoder
    if not get_settings().semantic_search:
        return None
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(get_settings().embedding_model)
        _encoder = lambda texts: model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
    except Exception as error:  # missing package or model weights
        _error = f"{type(error).__name__}: {error}"[:200]
    return _encoder


def status() -> dict:
    mode = "semantic" if encoder() else "keyword"
    return {"mode": mode, "error": _error, "enabled": get_settings().semantic_search}


def _index(db: Session):
    import faiss

    stamp = tuple(db.execute(select(func.count(DatasetRecord.id), func.max(DatasetRecord.updated_at))).one())
    with _lock:
        if _cache.get("stamp") != stamp:
            rows = db.execute(select(DatasetRecord.id, DatasetRecord.word, DatasetRecord.meaning,
                                     DatasetRecord.example)).all()
            vectors = encoder()([" — ".join(filter(None, r[1:])) for r in rows]).astype("float32")
            index = faiss.IndexFlatIP(vectors.shape[1])
            index.add(vectors)
            _cache.update(stamp=stamp, index=index, ids=[r[0] for r in rows])
    return _cache["index"], _cache["ids"]


def _keyword(db: Session, query: str, limit: int) -> list[tuple[str, float]]:
    q = normalize(query)
    tokens = [t for t in q.split() if len(t) > 1] or [q]
    scored = []
    for r in db.execute(select(DatasetRecord.id, DatasetRecord.word_norm, DatasetRecord.meaning_norm,
                               DatasetRecord.example)):
        example = normalize(r.example)
        score = 10.0 * (r.word_norm == q) + 5.0 * (q in r.word_norm) + 4.0 * (q in r.meaning_norm)
        for t in tokens:
            score += 2.0 * (t in r.word_norm) + 1.5 * (t in r.meaning_norm) + 0.5 * (t in example)
        if score:
            scored.append((r.id, score))
    scored.sort(key=lambda x: -x[1])
    top = scored[0][1] if scored else 1
    return [(i, round(s / top, 3)) for i, s in scored[:limit]]


def search(db: Session, query: str, limit: int = 20) -> tuple[str, list[tuple[str, float]]]:
    if encoder() and db.scalar(select(func.count(DatasetRecord.id))):
        index, ids = _index(db)
        scores, positions = index.search(encoder()([query]).astype("float32"), min(limit, len(ids)))
        return "semantic", [(ids[p], round(float(s), 3)) for s, p in zip(scores[0], positions[0]) if p >= 0]
    return "keyword", _keyword(db, query, limit)


def related(db: Session, record: DatasetRecord, limit: int = 8):
    mode, hits = search(db, " ".join(filter(None, [record.word, record.meaning])), limit + 1)
    return mode, [(i, s) for i, s in hits if i != record.id][:limit]
