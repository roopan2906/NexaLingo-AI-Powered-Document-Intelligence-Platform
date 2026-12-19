"""Document summarisation: transformer (abstractive) with a deterministic extractive fallback.

Large documents are never truncated silently:
* Abstractive path: the *whole* text is split into sentence-aligned chunks that respect the tokenizer's
  limit, every chunk is summarised, the intermediate summaries are merged and (if still too long for
  the model) summarised again until they fit - a map-reduce hierarchy.
* Extractive path: every sentence of the document is scored (linear time) before selection.
The result reports coverage (characters, sentences, chunks, passes) so the UI can show what was used.
"""
import logging
import re
from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from app.config import settings
from app.services import model_registry
from app.utils.text import STOPWORDS, analyze_text, split_sentences, word_count

logger = logging.getLogger("nexalingo.summarizer")

SUMMARY_TYPES = ["short", "detailed", "executive", "bullets", "chapter_wise", "key_findings"]
LENGTHS = ["short", "medium", "long"]

# number of sentences / bullets per (type, length) for the extractive engine
EXTRACT_N = {
    "short": {"short": 2, "medium": 3, "long": 5},
    "detailed": {"short": 6, "medium": 10, "long": 16},
    "executive": {"short": 3, "medium": 4, "long": 6},
    "bullets": {"short": 5, "medium": 8, "long": 12},
    "chapter_wise": {"short": 1, "medium": 2, "long": 3},
    "key_findings": {"short": 4, "medium": 7, "long": 10},
}
# max new tokens per abstractive pass for (type, length)
GEN_TOKENS = {"short": {"short": 50, "medium": 90, "long": 140}, "detailed": {"short": 160, "medium": 260, "long": 400}}
FINDING_CUES = re.compile(
    r"\b(?:found|find(?:ing)?s?|show(?:s|ed|n)?|result(?:s|ed)?|reveal(?:s|ed)?|demonstrat\w+|indicat\w+|conclude[sd]?|conclusion|increase[sd]?|decrease[sd]?|improv\w+|reduc\w+|"
    r"outperform\w*|significant(?:ly)?|achiev\w+|identif\w+|observ\w+|recommend\w*|key|main|important|critical|growth|decline)\b|\d+(?:\.\d+)?\s?%|[$€£₹]\s?\d",
    re.I,
)


class SummarizationError(RuntimeError):
    pass


@dataclass
class Sentence:
    text: str
    page: int
    idx: int
    heading: bool = False


def summarize(pages: list[tuple[int, str]], summary_type: str = "short", length: str = "medium", force_engine: str | None = None) -> dict:
    if summary_type not in SUMMARY_TYPES:
        raise SummarizationError(f"Unknown summary type '{summary_type}'.")
    if length not in LENGTHS:
        raise SummarizationError(f"Unknown summary length '{length}'.")
    sents = _sentences(pages)
    body = [s for s in sents if not s.heading and word_count(s.text) >= 4]
    if len(body) < 2:
        raise SummarizationError("The document does not contain enough text to summarise.")
    total_chars = sum(len(t) for _, t in pages)

    bundle = None if force_engine == "extractive" or summary_type == "key_findings" else model_registry.load_summarizer()
    if settings.ai_mode == "transformers" and bundle is None and force_engine != "extractive":
        raise SummarizationError("Transformer summarisation was required (AI_MODE=transformers) but the model could not be loaded.")
    meta = {"characters": total_chars, "sentences": len(body)}

    if summary_type == "chapter_wise":
        result = _chapter_wise(sents, length, bundle, meta)
    elif summary_type == "key_findings":
        picked = _select(body, EXTRACT_N["key_findings"][length], mode="findings")
        result = _compose_bullets(picked, "extractive-findings")
        meta["note"] = "Key findings are statements selected from the document (not rewritten) based on evidence cues such as results, figures and conclusions."
    elif summary_type == "bullets":
        if bundle is not None:
            text, info = _abstractive(body, bundle, GEN_TOKENS["short"]["long" if length != "short" else "medium"])
            meta.update(info)
            bullets = [s.strip() for s in split_sentences(text)]
            result = {"content": "\n".join(f"• {b}" for b in bullets), "bullets": bullets, "sections": [], "engine": _engine_name(bundle)}
        else:
            result = _compose_bullets(_select(body, EXTRACT_N["bullets"][length], mode="central"), "extractive-centroid")
    elif summary_type == "executive":
        result = _executive(body, length, bundle, meta)
    else:  # short | detailed
        tokens = GEN_TOKENS[summary_type][length]
        if bundle is not None:
            text, info = _abstractive(body, bundle, tokens)
            meta.update(info)
            result = {"content": text, "bullets": [], "sections": [], "engine": _engine_name(bundle)}
        else:
            picked = _select(body, EXTRACT_N[summary_type][length], mode="central")
            result = {"content": " ".join(s.text for s in picked), "bullets": [], "sections": [], "engine": "extractive-centroid",
                      "refs": [s.page for s in picked]}
    result["meta"] = {**meta, **result.get("meta", {})}
    result["meta"]["abstractive"] = result["engine"].startswith("transformers")
    if not result["meta"]["abstractive"]:
        result["meta"]["engine_note"] = (
            "Generated with the extractive fallback (sentences selected from the document). "
            "Install the transformer stack and model weights for abstractive summaries."
        )
    return result


# ----------------------------------------------------------------------------- helpers
def _sentences(pages: list[tuple[int, str]]) -> list[Sentence]:
    out: list[Sentence] = []
    for page, text in pages:
        for s, head in analyze_text(text):
            out.append(Sentence(s, page, len(out), heading=head))
    return out


def _engine_name(bundle) -> str:
    return f"transformers:{settings.summarizer_model}"


def _select(sents: list[Sentence], n: int, mode: str = "central") -> list[Sentence]:
    """Score every sentence (centroid similarity + position + cues) and choose n with MMR redundancy control."""
    n = max(1, min(n, len(sents) if len(sents) <= 3 else max(2, int(len(sents) * 0.75))))
    texts = [s.text for s in sents]
    try:
        vec = TfidfVectorizer(stop_words=list(STOPWORDS), sublinear_tf=True, ngram_range=(1, 2), min_df=1)
        X = vec.fit_transform(texts)
    except ValueError:
        return sents[:n]
    centroid = np.asarray(X.mean(axis=0)).ravel()
    norm = np.linalg.norm(centroid) or 1.0
    sims = np.asarray(X @ centroid).ravel() / norm
    base = sims / (sims.max() or 1.0)
    pos = np.array([1.0 - min(i / max(len(sents), 1), 1.0) for i in range(len(sents))])
    lens = np.array([word_count(t) for t in texts])
    len_pen = np.where((lens < 6) | (lens > 70), 0.6, 1.0)
    cue = np.array([min(len(FINDING_CUES.findall(t)), 3) / 3 for t in texts])
    if mode == "findings":
        score = (0.45 * cue + 0.4 * base + 0.15 * pos) * len_pen
        score = np.where(cue > 0, score, score * 0.4)
    else:
        score = (0.7 * base + 0.2 * pos + 0.1 * cue) * len_pen
    chosen: list[int] = []
    remaining = set(range(len(sents)))
    dense_cache = {}
    while remaining and len(chosen) < n:
        best, best_val = None, -1e9
        for i in remaining:
            red = 0.0
            if chosen:
                red = max(float(X[i].multiply(X[j]).sum()) for j in chosen)  # TF-IDF rows are L2-normalised
            val = 0.75 * score[i] - 0.25 * red
            if val > best_val:
                best, best_val = i, val
        chosen.append(best)
        remaining.discard(best)
    return [sents[i] for i in sorted(chosen)]


def _compose_bullets(picked: list[Sentence], engine: str) -> dict:
    bullets = [s.text for s in picked]
    return {
        "content": "\n".join(f"• {b}" for b in bullets), "bullets": bullets, "sections": [], "engine": engine,
        "meta": {"source_pages": [s.page for s in picked]},
    }


def _executive(body: list[Sentence], length: str, bundle, meta: dict) -> dict:
    n_points = {"short": 3, "medium": 5, "long": 7}[length]
    if bundle is not None:
        overview, info = _abstractive(body, bundle, GEN_TOKENS["short"][length])
        meta.update(info)
        engine = _engine_name(bundle)
    else:
        overview = " ".join(s.text for s in _select(body, EXTRACT_N["executive"][length], mode="central"))
        engine = "extractive-centroid"
    findings = _select(body, n_points, mode="findings")
    rec = [s for s in body if re.search(r"\b(?:recommend\w*|should|conclude[sd]?|in conclusion|next steps?|propose[sd]?)\b", s.text, re.I)]
    rec_sent = _select(rec, 1, mode="central")[0].text if rec else None
    sections = [{"title": "Overview", "content": overview}, {"title": "Key points", "bullets": [s.text for s in findings]}]
    if rec_sent:
        sections.append({"title": "Conclusion / recommendation", "content": rec_sent})
    content = "EXECUTIVE SUMMARY\n\nOverview\n" + overview + "\n\nKey points\n" + "\n".join(f"• {s.text}" for s in findings)
    if rec_sent:
        content += "\n\nConclusion / recommendation\n" + rec_sent
    return {"content": content, "bullets": [s.text for s in findings], "sections": sections, "engine": engine, "meta": {"source_pages": sorted({s.page for s in findings})}}


def _chapter_wise(sents: list[Sentence], length: str, bundle, meta: dict) -> dict:
    sections: list[dict] = []
    current = {"title": None, "pages": set(), "sents": []}
    for s in sents:
        if s.heading and len(s.text.split()) <= 12:
            if current["sents"]:
                sections.append(current)
            current = {"title": s.text, "pages": {s.page}, "sents": []}
        else:
            current["sents"].append(s)
            current["pages"].add(s.page)
    if current["sents"]:
        sections.append(current)
    sections = [sec for sec in sections if sum(word_count(s.text) for s in sec["sents"]) >= 25]
    detected = len(sections) >= 2 and any(sec["title"] for sec in sections)
    if not detected:  # fall back to page groups
        by_page: dict[int, list[Sentence]] = {}
        for s in sents:
            if not s.heading:
                by_page.setdefault(s.page, []).append(s)
        group = max(1, len(by_page) // 8 + (1 if len(by_page) > 8 else 0))
        keys = sorted(by_page)
        sections = []
        for i in range(0, len(keys), group):
            ks = keys[i : i + group]
            sections.append({"title": f"Page {ks[0]}" if len(ks) == 1 else f"Pages {ks[0]}–{ks[-1]}", "pages": set(ks), "sents": [s for k in ks for s in by_page[k]]})
        meta["note"] = "No clear chapter headings were detected, so the document was divided by page ranges."
    out, bullets, engine = [], [], "extractive-centroid"
    for sec in sections:
        body = [s for s in sec["sents"] if word_count(s.text) >= 4]
        if not body:
            continue
        if bundle is not None:
            text, _ = _abstractive(body, bundle, GEN_TOKENS["short"]["short" if length == "short" else "medium"])
            engine = _engine_name(bundle)
        else:
            text = " ".join(s.text for s in _select(body, EXTRACT_N["chapter_wise"][length], mode="central"))
        pgs = sorted(sec["pages"])
        out.append({"title": sec["title"] or "Untitled section", "pages": pgs, "content": text})
        bullets.append(f"{sec['title'] or 'Untitled section'}: {text}")
    if not out:
        raise SummarizationError("No sections with enough text were found to summarise.")
    content = "\n\n".join(f"{o['title']} (p. {o['pages'][0]}{'–' + str(o['pages'][-1]) if len(o['pages']) > 1 else ''})\n{o['content']}" for o in out)
    return {"content": content, "bullets": [], "sections": out, "engine": engine, "meta": {"section_count": len(out)}}


# ----------------------------------------------------------------------------- abstractive path
def _abstractive(body: list[Sentence], bundle, max_new_tokens: int) -> tuple[str, dict]:
    tok, model = bundle
    limit = int(min(getattr(tok, "model_max_length", 1024) or 1024, 1024)) - 24
    texts = [s.text for s in body]
    chunks = _token_chunks(texts, tok, limit)
    passes, total_chunks = 0, len(chunks)
    summaries = chunks
    while True:
        passes += 1
        # each chunk's summary budget shrinks as the number of chunks grows so merged text converges
        per = max(48, min(max_new_tokens, limit // max(2, len(summaries))))
        if len(summaries) == 1:
            per = max_new_tokens
        summaries = [_generate(tok, model, c, per) for c in summaries]
        merged = " ".join(summaries)
        if len(summaries) == 1:
            return merged, {"chunks": total_chunks, "chunks_summarized": total_chunks, "passes": passes, "chunk_token_limit": limit}
        if len(tok.encode(merged, add_special_tokens=False)) <= limit:
            summaries = [merged]
        else:
            summaries = _token_chunks(split_sentences(merged), tok, limit)
        if passes > 8:  # safety guard against non-converging inputs
            raise SummarizationError("The document is too large to condense within the processing limits.")


def _token_chunks(sentences: list[str], tok, limit: int) -> list[str]:
    chunks, cur, cur_len = [], [], 0
    for s in sentences:
        n = len(tok.encode(s, add_special_tokens=False))
        if n > limit:  # a single oversized sentence is split on word boundaries, never dropped
            words, piece = s.split(), []
            for w in words:
                piece.append(w)
                if len(tok.encode(" ".join(piece), add_special_tokens=False)) >= limit - 8:
                    if cur:
                        chunks.append(" ".join(cur)); cur, cur_len = [], 0
                    chunks.append(" ".join(piece)); piece = []
            if piece:
                cur, cur_len = piece, len(tok.encode(" ".join(piece), add_special_tokens=False))
            continue
        if cur_len + n > limit and cur:
            chunks.append(" ".join(cur)); cur, cur_len = [], 0
        cur.append(s); cur_len += n
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def _generate(tok, model, text: str, max_new_tokens: int) -> str:
    import torch

    inputs = tok(text, return_tensors="pt", truncation=False)
    n_in = inputs["input_ids"].shape[1]
    inputs = {k: v.to(model.device) for k, v in inputs.items()}
    with torch.no_grad():
        out = model.generate(
            **inputs, max_new_tokens=int(min(max_new_tokens, max(24, n_in))), min_length=min(20, max_new_tokens // 2),
            num_beams=4, no_repeat_ngram_size=3, length_penalty=1.0, early_stopping=True,
        )
    return tok.decode(out[0], skip_special_tokens=True).strip()
