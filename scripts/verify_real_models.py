#!/usr/bin/env python3
"""Verify the REAL Hugging Face models on a small document.

Run this on a machine that can reach huggingface.co (the unit tests mock heavy models):

    cd backend
    pip install -r requirements-ml.txt
    AI_MODE=transformers python ../scripts/verify_real_models.py

It forces `AI_MODE=transformers`, so a model that cannot be loaded is reported as FAILED instead of silently
falling back to the lightweight engine. Models are loaded one at a time and released in between. Output is a
plain report; it does not assert quality, it shows what each engine actually produced for you to inspect.
Exit code is 0 only if every checked model loaded and produced output.
"""
from __future__ import annotations

import gc
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("AI_MODE", "transformers")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.config import settings  # noqa: E402
from app.services import classifier, model_registry, summarizer, translation_service
from app.services.embedding_service import embedding_service  # noqa: E402

SAMPLE = Path(__file__).resolve().parent.parent / "samples" / "project_phoenix_v1.txt"
RESULTS: list[tuple[str, bool, str, float]] = []


def check(name: str, fn):
    t0 = time.time()
    try:
        out = fn()
        RESULTS.append((name, True, str(out)[:300].replace("\n", " "), time.time() - t0))
    except Exception as exc:  # noqa: BLE001 - report and continue
        RESULTS.append((name, False, f"{type(exc).__name__}: {exc}"[:300], time.time() - t0))
    finally:
        model_registry.registry.reset()
        gc.collect()


def main() -> int:
    text = SAMPLE.read_text(encoding="utf-8")
    pages = [(1, text)]
    print(f"ai_mode={settings.ai_mode}  sample={SAMPLE.name} ({len(text.split())} words)\n")

    def summ():
        r = summarizer.summarize(pages, "short", "short")
        assert r["meta"]["abstractive"] and r["engine"].startswith("transformers:"), f"fell back to {r['engine']}"
        return f"{r['engine']} -> {r['content']}"

    def emb():
        mat, engine = embedding_service.embed(["automated contract review", "weather forecast for Paris"])
        assert engine.startswith("sentence-transformers"), f"fell back to {engine}"
        return f"{engine} shape={mat.shape}"

    def zs():
        r = classifier.classify(text)
        assert r["method"].startswith("zero-shot"), f"method was {r['method']}"
        return f"{r['category']} ({r['confidence']:.2f}) via {r['method']}"

    def tr():
        r = translation_service.translate("The project will finish in December.", "en", "fr")
        return f"{r['engine']} -> {r['text']}"

    def ner():
        bundle = model_registry.load_ner()
        assert bundle is not None, "NER model unavailable"
        return "loaded " + settings.ner_model

    def qa():
        bundle = model_registry.load_qa_generator()
        assert bundle is not None, "QA generator unavailable"
        return "loaded " + settings.qa_model

    for name, fn in [("summarizer (abstractive)", summ), ("embeddings", emb), ("zero-shot classifier", zs), ("translation (NLLB)", tr), ("NER", ner), ("QA generator", qa)]:
        check(name, fn)

    width = max(len(n) for n, *_ in RESULTS)
    for name, ok, detail, secs in RESULTS:
        print(f"[{'PASS' if ok else 'FAIL'}] {name.ljust(width)}  {secs:6.1f}s  {detail}")
    failed = [n for n, ok, *_ in RESULTS if not ok]
    print("\nAll real models verified." if not failed else f"\nFailed: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
