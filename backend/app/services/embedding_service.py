"""Sentence embeddings.

Primary engine: Sentence Transformers (``EMBEDDING_MODEL``).
Fallback engine ("hashing-bow"): signed feature hashing over stemmed unigrams+bigrams. It is purely
lexical (no synonym understanding) but deterministic, offline and dependency-light, so retrieval
still works when transformer weights cannot be loaded. The engine name is stored with every vector
file so stale vectors are rebuilt automatically when the engine changes.
"""
import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer

from app.config import settings
from app.services import model_registry
from app.utils.text import content_tokens

HASH_DIM = 2048


def _analyzer(text: str) -> list[str]:
    toks = content_tokens(text)
    return toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]


_hasher = HashingVectorizer(n_features=HASH_DIM, analyzer=_analyzer, alternate_sign=True, norm="l2", dtype=np.float32)


class EmbeddingService:
    def engine(self) -> str:
        model = model_registry.load_embedder()
        return f"sentence-transformers:{settings.embedding_model}" if model is not None else "hashing-bow"

    @property
    def is_semantic(self) -> bool:
        return self.engine().startswith("sentence-transformers")

    def embed(self, texts: list[str]) -> tuple[np.ndarray, str]:
        """Return (L2-normalised float32 matrix, engine name)."""
        if not texts:
            return np.zeros((0, HASH_DIM), dtype=np.float32), self.engine()
        model = model_registry.load_embedder()
        if model is not None:
            vecs = model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
            return np.asarray(vecs, dtype=np.float32), f"sentence-transformers:{settings.embedding_model}"
        mat = _hasher.transform(texts).toarray().astype(np.float32)
        return mat, "hashing-bow"

    def embed_query(self, query: str) -> tuple[np.ndarray, str]:
        mat, engine = self.embed([query])
        return mat[0], engine

    def relevance_threshold(self, engine: str) -> float:
        """Minimum cosine similarity for a chunk to count as relevant evidence."""
        return 0.30 if engine.startswith("sentence-transformers") else 0.03


embedding_service = EmbeddingService()
