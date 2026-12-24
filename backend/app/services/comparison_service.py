"""Deterministic document comparison (difflib + TF-IDF + regex), no generative model involved."""
import difflib
import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from app.services.entity_extractor import RE_DATE, RE_MONEY, RE_PERCENT
from app.utils.text import STOPWORDS, analyze_text, clean_excerpt, split_sentences, tokenize

MODIFIED_THRESHOLD = 0.55
MAX_ROWS = 1500
RE_NUMBER_CTX = re.compile(r"((?:[A-Za-z][\w\-]*\s+){1,3})?([$€£₹]?\s?\d[\d,]*(?:\.\d+)?\s?(?:%|percent|million|billion|thousand|crore|lakh|k|m)?)", re.I)


def compare_documents(a_pages: list[tuple[int, str]], b_pages: list[tuple[int, str]], a_entities: list[dict], b_entities: list[dict]) -> dict:
    sa = _sents(a_pages)
    sb = _sents(b_pages)
    if not sa or not sb:
        raise ValueError("Both documents need extractable text to be compared.")
    rows = _align(sa, sb)
    counts = {k: sum(1 for r in rows if r["type"] == k) for k in ("same", "modified", "added", "removed")}
    similarity = _tfidf_similarity([s["text"] for s in sa], [s["text"] for s in sb])
    seq_ratio = round(difflib.SequenceMatcher(None, [s["text"] for s in sa], [s["text"] for s in sb], autojunk=False).ratio(), 4)
    common_sections = _sections(a_pages, b_pages)
    numbers = _number_differences(sa, sb)
    entity_diff = _entity_diff(a_entities, b_entities)
    truncated = len(rows) > MAX_ROWS
    shown = rows
    if truncated:  # keep all differences, trim unchanged rows first
        diff_rows = [r for r in rows if r["type"] != "same"]
        shown = diff_rows[:MAX_ROWS]
    summary = _summary(counts, similarity, common_sections, numbers, entity_diff)
    return {
        "similarity": round(float(similarity), 4),
        "sequence_similarity": seq_ratio,
        "counts": counts,
        "rows": shown,
        "rows_truncated": truncated,
        "total_rows": len(rows),
        "common_sections": common_sections,
        "numeric_differences": numbers,
        "entity_differences": entity_diff,
        "summary": summary,
        "method": "difflib sentence alignment + TF-IDF cosine similarity + regex/NER set comparison (deterministic)",
    }


def _sents(pages: list[tuple[int, str]]) -> list[dict]:
    out = []
    for page, text in pages:
        for s in split_sentences(text):
            if len(s) >= 3:
                out.append({"text": s, "page": page})
    return out


def _norm(s: str) -> str:
    return " ".join(tokenize(s))


def _align(sa: list[dict], sb: list[dict]) -> list[dict]:
    ta, tb = [_norm(s["text"]) for s in sa], [_norm(s["text"]) for s in sb]
    sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
    rows: list[dict] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                rows.append(_row("same", sa[i], sb[j], 1.0))
        elif tag == "delete":
            rows.extend(_row("removed", sa[i], None, 0.0) for i in range(i1, i2))
        elif tag == "insert":
            rows.extend(_row("added", None, sb[j], 0.0) for j in range(j1, j2))
        else:
            rows.extend(_pair_block(sa[i1:i2], sb[j1:j2]))
    return rows


def _pair_block(a: list[dict], b: list[dict]) -> list[dict]:
    """Within a replaced block, greedily pair the most similar sentences as 'modified'."""
    rows: list[dict] = []
    used_b: set[int] = set()
    pending = []
    for ai, sa in enumerate(a):
        best, best_r = None, 0.0
        for bi, sb in enumerate(b):
            if bi in used_b:
                continue
            r = difflib.SequenceMatcher(None, _norm(sa["text"]).split(), _norm(sb["text"]).split(), autojunk=False).ratio()
            if r > best_r:
                best, best_r = bi, r
        if best is not None and best_r >= MODIFIED_THRESHOLD:
            used_b.add(best)
            pending.append((ai, best, best_r))
        else:
            pending.append((ai, None, 0.0))
    pair_by_a = {ai: (bi, r) for ai, bi, r in pending if bi is not None}
    emitted_b: set[int] = set()
    bi_cursor = 0
    for ai, sa in enumerate(a):
        if ai in pair_by_a:
            bi, r = pair_by_a[ai]
            for k in range(bi_cursor, bi):  # unmatched b sentences before the paired one
                if k not in used_b and k not in emitted_b:
                    rows.append(_row("added", None, b[k], 0.0)); emitted_b.add(k)
            rows.append(_row("modified", sa, b[bi], r)); emitted_b.add(bi)
            bi_cursor = bi + 1
        else:
            rows.append(_row("removed", sa, None, 0.0))
    for k, sb in enumerate(b):
        if k not in emitted_b:
            rows.append(_row("added", None, sb, 0.0))
    return rows


def _row(kind: str, left: dict | None, right: dict | None, sim: float) -> dict:
    row = {
        "type": kind,
        "left": left["text"] if left else None, "left_page": left["page"] if left else None,
        "right": right["text"] if right else None, "right_page": right["page"] if right else None,
        "similarity": round(sim, 3),
    }
    if kind == "modified":
        row["diff"] = _word_diff(left["text"], right["text"])
    return row


def _word_diff(a: str, b: str) -> dict:
    wa, wb = a.split(), b.split()
    sm = difflib.SequenceMatcher(None, [w.lower().strip(".,;:") for w in wa], [w.lower().strip(".,;:") for w in wb], autojunk=False)
    left, right = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            left.append({"t": " ".join(wa[i1:i2]), "k": "same"}); right.append({"t": " ".join(wb[j1:j2]), "k": "same"})
        else:
            if i2 > i1:
                left.append({"t": " ".join(wa[i1:i2]), "k": "removed"})
            if j2 > j1:
                right.append({"t": " ".join(wb[j1:j2]), "k": "added"})
    return {"left": left, "right": right}


def _tfidf_similarity(a: list[str], b: list[str]) -> float:
    docs = [" ".join(a), " ".join(b)]
    try:
        X = TfidfVectorizer(stop_words=list(STOPWORDS), sublinear_tf=True, ngram_range=(1, 2)).fit_transform(docs)
        return float((X[0] @ X[1].T).toarray()[0, 0])
    except ValueError:
        return 0.0


def _sections(a_pages, b_pages) -> list[dict]:
    def heads(pages):
        return {re.sub(r"^\d+(?:\.\d+)*[.)]?\s*", "", s).strip().lower(): s for _, t in pages for s, h in analyze_text(t) if h}

    ha, hb = heads(a_pages), heads(b_pages)
    common = sorted(set(ha) & set(hb))
    return [{"title": ha[k], "status": "common"} for k in common] + [{"title": ha[k], "status": "only_in_a"} for k in sorted(set(ha) - set(hb))] + [{"title": hb[k], "status": "only_in_b"} for k in sorted(set(hb) - set(ha))]


def _number_differences(sa: list[dict], sb: list[dict]) -> list[dict]:
    def collect(sents):
        d: dict[str, list[tuple[str, int, str]]] = {}
        for s in sents:
            for m in list(RE_MONEY.finditer(s["text"])) + list(RE_PERCENT.finditer(s["text"])):
                before = re.findall(r"[A-Za-z]{3,}", s["text"][max(0, m.start() - 40) : m.start()])
                label = " ".join(w.lower() for w in before[-2:] if w.lower() not in STOPWORDS) or "(unlabelled)"
                d.setdefault(label, []).append((m.group().strip(), s["page"], clean_excerpt(s["text"], 160)))
        return d

    ca, cb = collect(sa), collect(sb)
    out = []
    for label in sorted(set(ca) & set(cb)):
        va = [v[0] for v in ca[label]]
        vb = [v[0] for v in cb[label]]
        if sorted(va) != sorted(vb) and label != "(unlabelled)":
            out.append({"label": label, "a_values": va, "b_values": vb, "a_page": ca[label][0][1], "b_page": cb[label][0][1], "a_context": ca[label][0][2], "b_context": cb[label][0][2]})
    only_a = sorted({v[0] for vs in ca.values() for v in vs} - {v[0] for vs in cb.values() for v in vs})
    only_b = sorted({v[0] for vs in cb.values() for v in vs} - {v[0] for vs in ca.values() for v in vs})
    if only_a or only_b:
        out.append({"label": "all figures (money / percentages)", "a_values": only_a, "b_values": only_b, "a_page": None, "b_page": None, "a_context": "Values present only in document A", "b_context": "Values present only in document B"})
    return out[:100]


def _entity_diff(a: list[dict], b: list[dict]) -> dict:
    result = {}
    for cat in ("DATE", "PERSON", "ORGANIZATION", "LOCATION", "MONEY", "EMAIL"):
        sa = {e["text"].lower(): e["text"] for e in a if e["category"] == cat}
        sb = {e["text"].lower(): e["text"] for e in b if e["category"] == cat}
        result[cat] = {
            "common": sorted(sa[k] for k in set(sa) & set(sb)),
            "only_in_a": sorted(sa[k] for k in set(sa) - set(sb)),
            "only_in_b": sorted(sb[k] for k in set(sb) - set(sa)),
        }
    return result


def _summary(counts, similarity, sections, numbers, ent) -> str:
    total = sum(counts.values()) or 1
    lines = [
        f"Overall text similarity is {similarity * 100:.0f}% (TF-IDF cosine). {counts['same']} of {total} aligned statements are identical, "
        f"{counts['modified']} were modified, {counts['removed']} appear only in Document A and {counts['added']} appear only in Document B.",
    ]
    common = [s for s in sections if s["status"] == "common"]
    if sections:
        lines.append(f"{len(common)} section heading(s) are shared; {sum(1 for s in sections if s['status'] == 'only_in_a')} only in A, {sum(1 for s in sections if s['status'] == 'only_in_b')} only in B.")
    if numbers:
        lines.append(f"{len(numbers)} numerical difference(s) were found (money values and percentages).")
    dates = ent.get("DATE", {})
    if dates and (dates["only_in_a"] or dates["only_in_b"]):
        lines.append(f"Dates: {len(dates['common'])} shared, {len(dates['only_in_a'])} only in A, {len(dates['only_in_b'])} only in B.")
    return " ".join(lines)
