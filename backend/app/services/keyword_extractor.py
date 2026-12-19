"""Keyword, key-phrase, topic and technical-term extraction (TF-IDF + NMF, no model download needed)."""
import re
from collections import Counter

import numpy as np
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from app.utils.text import STOPWORDS, tokenize

_STOP = set(ENGLISH_STOP_WORDS) | STOPWORDS
_ACRONYM = re.compile(r"\b[A-Z][A-Z0-9]{1,7}\b")
_TECH = re.compile(r"\b(?:[A-Za-z]+(?:-[A-Za-z0-9]+)+|[a-z]+[A-Z][A-Za-z]+|[A-Za-z]+\d+[A-Za-z0-9]*)\b")
_BAD_EDGE = re.compile(r"^(?:\d+|.)$")


def _valid_term(term: str) -> bool:
    parts = term.split()
    if parts[0] in _STOP or parts[-1] in _STOP:
        return False
    if any(_BAD_EDGE.match(p) for p in (parts[0], parts[-1])):
        return False
    return not all(p.isdigit() for p in parts)


def extract_keywords(chunks: list[str], top_n: int = 20) -> dict:
    """Return keywords, keyphrases, frequent terms, technical terms and topics for a list of text chunks."""
    chunks = [c for c in chunks if c and c.strip()]
    if not chunks:
        return {"keywords": [], "keyphrases": [], "frequent_terms": [], "technical_terms": [], "topics": []}
    full = "\n".join(chunks)

    # --- TF-IDF over chunks (chunks act as pseudo-documents) -----------------------------
    vec = TfidfVectorizer(
        lowercase=True, stop_words=list(_STOP), ngram_range=(1, 3), token_pattern=r"(?u)\b[^\W\d_][\w\-]+\b",
        sublinear_tf=True, min_df=1, max_features=20000,
    )
    try:
        X = vec.fit_transform(chunks)
    except ValueError:
        return {"keywords": [], "keyphrases": [], "frequent_terms": [], "technical_terms": [], "topics": []}
    terms = np.array(vec.get_feature_names_out())
    scores = np.asarray(X.sum(axis=0)).ravel()
    # reward terms spread across chunks a little, and prefer multiword phrases slightly
    df = np.asarray((X > 0).sum(axis=0)).ravel()
    scores = scores * (1 + 0.15 * np.log1p(df))
    order = np.argsort(-scores)

    uni, phrases = [], []
    for i in order:
        t = terms[i]
        if not _valid_term(t):
            continue
        n = len(t.split())
        if n == 1 and len(uni) < top_n:
            uni.append((t, float(scores[i])))
        elif n > 1 and len(phrases) < top_n:
            # skip phrases dominated by an already-selected longer phrase
            if not any(t in p for p, _ in phrases):
                phrases.append((t, float(scores[i])))
        if len(uni) >= top_n and len(phrases) >= top_n:
            break
    top = max([s for _, s in uni] + [s for _, s in phrases] + [1e-9])
    keywords = [{"term": t, "score": round(s / top, 3)} for t, s in uni]
    keyphrases = [{"term": t, "score": round(s / top, 3)} for t, s in phrases]

    # --- frequent terms ---------------------------------------------------------------
    counts = Counter(w for w in tokenize(full) if w not in _STOP and len(w) > 2 and not w.isdigit())
    frequent = [{"term": t, "count": c} for t, c in counts.most_common(top_n)]

    # --- technical terms ----------------------------------------------------------------
    tech: Counter = Counter()
    for m in _ACRONYM.findall(full):
        if m.lower() not in _STOP and not m.isdigit():
            tech[m] += 1
    for m in _TECH.findall(full):
        if len(m) > 3:
            tech[m] += 1
    technical = [{"term": t, "count": c} for t, c in tech.most_common(top_n) if c >= 1][:top_n]

    # --- topics (NMF on tf-idf) -------------------------------------------------------
    topics = _topics(chunks)
    return {"keywords": keywords, "keyphrases": keyphrases, "frequent_terms": frequent, "technical_terms": technical, "topics": topics}


def _topics(chunks: list[str], max_topics: int = 5, words: int = 6) -> list[dict]:
    if len(chunks) < 4:
        return []
    vec = TfidfVectorizer(stop_words=list(_STOP), token_pattern=r"(?u)\b[^\W\d_][\w\-]{2,}\b", max_df=0.8, min_df=2, sublinear_tf=True)
    try:
        X = vec.fit_transform(chunks)
    except ValueError:
        return []
    k = max(1, min(max_topics, len(chunks) // 3, X.shape[1] // 3))
    if X.shape[1] < 3 or k < 1:
        return []
    model = NMF(n_components=k, init="nndsvda", random_state=0, max_iter=300)
    W = model.fit_transform(X)
    names = np.array(vec.get_feature_names_out())
    weights = W.sum(axis=0)
    total = weights.sum() or 1
    out = []
    for idx in np.argsort(-weights):
        comp = model.components_[idx]
        top = names[np.argsort(-comp)[:words]]
        if comp.max() <= 0:
            continue
        out.append({"label": ", ".join(top[:3]), "terms": list(top), "weight": round(float(weights[idx] / total), 3)})
    return out
