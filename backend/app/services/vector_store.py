"""Per-document vector storage with FAISS (numpy fallback).

Layout: ``<vector_dir>/<user_id>/<document_id>.npz`` holding chunk ids, the matrix and the engine
name. Paths are always derived from the *authenticated* user id, so one user can never load another
user's vectors even if a foreign document id is passed in.
"""
import logging
import shutil
from pathlib import Path

import numpy as np

from app.config import settings

logger = logging.getLogger("nexalingo.vectors")

try:  # pragma: no cover - import guard
    import faiss  # type: ignore

    HAS_FAISS = True
except Exception:  # noqa: BLE001
    faiss = None
    HAS_FAISS = False


def _path(user_id: int, document_id: int) -> Path:
    return settings.vector_dir / str(int(user_id)) / f"{int(document_id)}.npz"


def save(user_id: int, document_id: int, chunk_ids: list[int], matrix: np.ndarray, engine: str) -> None:
    p = _path(user_id, document_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(p, chunk_ids=np.asarray(chunk_ids, dtype=np.int64), matrix=matrix.astype(np.float32), engine=np.asarray(engine))


def load(user_id: int, document_id: int) -> tuple[np.ndarray, np.ndarray, str] | None:
    p = _path(user_id, document_id)
    if not p.exists():
        return None
    with np.load(p, allow_pickle=False) as z:
        return z["chunk_ids"], z["matrix"], str(z["engine"])


def delete(user_id: int, document_id: int) -> None:
    _path(user_id, document_id).unlink(missing_ok=True)


def delete_user(user_id: int) -> None:
    shutil.rmtree(settings.vector_dir / str(int(user_id)), ignore_errors=True)


def search(user_id: int, document_ids: list[int], query: np.ndarray, engine: str, top_k: int) -> list[tuple[int, int, float]]:
    """Return [(chunk_id, document_id, score)] sorted by descending cosine similarity.

    Only vectors built by ``engine`` are searched; callers must rebuild stale ones first.
    """
    ids: list[np.ndarray] = []
    mats: list[np.ndarray] = []
    docs: list[np.ndarray] = []
    for doc_id in document_ids:
        item = load(user_id, doc_id)
        if item is None:
            continue
        chunk_ids, matrix, eng = item
        if eng != engine or matrix.shape[1] != query.shape[0] or len(chunk_ids) == 0:
            continue
        ids.append(chunk_ids)
        mats.append(matrix)
        docs.append(np.full(len(chunk_ids), doc_id, dtype=np.int64))
    if not mats:
        return []
    all_ids, all_docs, all_mat = np.concatenate(ids), np.concatenate(docs), np.vstack(mats)
    k = min(top_k, len(all_ids))
    q = query.astype(np.float32).reshape(1, -1)
    if HAS_FAISS:
        index = faiss.IndexFlatIP(all_mat.shape[1])
        index.add(np.ascontiguousarray(all_mat))
        scores, idx = index.search(q, k)
        pairs = [(int(i), float(s)) for i, s in zip(idx[0], scores[0]) if i >= 0]
    else:
        sims = all_mat @ q[0]
        order = np.argsort(-sims)[:k]
        pairs = [(int(i), float(sims[i])) for i in order]
    return [(int(all_ids[i]), int(all_docs[i]), s) for i, s in pairs]
