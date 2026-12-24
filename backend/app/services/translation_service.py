"""Language detection and translation (NLLB-200 distilled, loaded lazily and only once)."""
import re

from app.config import settings
from app.services import model_registry
from app.utils.text import split_sentences

LANGUAGES = {
    "en": {"name": "English", "nllb": "eng_Latn"},
    "ta": {"name": "Tamil", "nllb": "tam_Taml"},
    "hi": {"name": "Hindi", "nllb": "hin_Deva"},
    "fr": {"name": "French", "nllb": "fra_Latn"},
    "de": {"name": "German", "nllb": "deu_Latn"},
    "ja": {"name": "Japanese", "nllb": "jpn_Jpan"},
}


class TranslationUnavailable(RuntimeError):
    pass


class UnsupportedLanguage(ValueError):
    pass


_SCRIPTS = [
    ("ta", re.compile(r"[\u0B80-\u0BFF]")),
    ("hi", re.compile(r"[\u0900-\u097F]")),
    ("ja", re.compile(r"[\u3040-\u30FF\u4E00-\u9FFF]")),
]


def detect_language(text: str) -> dict:
    """Return {code, name, confidence, supported}. Script checks first, then langdetect."""
    sample = (text or "")[:5000]
    letters = [c for c in sample if c.isalpha()]
    if len(letters) < 20:
        return {"code": None, "name": "Unknown", "confidence": 0.0, "supported": False}
    for code, rx in _SCRIPTS:
        hits = len(rx.findall(sample))
        if hits / len(letters) > 0.3:
            return {"code": code, "name": LANGUAGES[code]["name"], "confidence": round(min(0.99, hits / len(letters) + 0.2), 2), "supported": True}
    try:
        from langdetect import DetectorFactory, detect_langs

        DetectorFactory.seed = 0
        best = detect_langs(sample)[0]
        code = best.lang.split("-")[0]
        return {"code": code, "name": LANGUAGES.get(code, {}).get("name", code), "confidence": round(best.prob, 2), "supported": code in LANGUAGES}
    except Exception:  # noqa: BLE001
        return {"code": None, "name": "Unknown", "confidence": 0.0, "supported": False}


def language_status() -> dict:
    states = {s["key"]: s for s in model_registry.registry.status()}
    return {
        "languages": [{"code": c, "name": v["name"]} for c, v in LANGUAGES.items()],
        "model": settings.translation_model,
        "transformers_installed": model_registry.transformers_installed(),
        "model_state": states.get("translator"),
    }


def translate(text: str, source: str | None, target: str) -> dict:
    if target not in LANGUAGES:
        raise UnsupportedLanguage(f"Target language '{target}' is not supported. Supported: {', '.join(LANGUAGES)}.")
    if source and source not in LANGUAGES:
        raise UnsupportedLanguage(f"Source language '{source}' is not supported. Supported: {', '.join(LANGUAGES)}.")
    if not text.strip():
        raise ValueError("There is no text to translate.")
    source = source or detect_language(text)["code"]
    if source is None or source not in LANGUAGES:
        raise UnsupportedLanguage("The source language could not be detected or is not supported. Please choose it manually.")
    if source == target:
        return {"text": text, "source": source, "target": target, "engine": "none (same language)", "chunks": 0}
    bundle = model_registry.load_translator()
    if bundle is None:
        raise TranslationUnavailable(
            f"The translation model ({settings.translation_model}) is not available on this server. "
            "Install the ML requirements and make the model reachable (see docs/setup_guide.md)."
        )
    tok, model = bundle
    tok.src_lang = LANGUAGES[source]["nllb"]
    forced = tok.convert_tokens_to_ids(LANGUAGES[target]["nllb"])
    pieces = _batch_sentences(text)
    out: list[str] = []
    for batch in pieces:
        enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=256).to(model.device)
        with _no_grad():
            gen = model.generate(**enc, forced_bos_token_id=forced, max_new_tokens=300, num_beams=3)
        out.extend(tok.batch_decode(gen, skip_special_tokens=True))
    sep = "" if target == "ja" else " "
    return {"text": sep.join(out), "source": source, "target": target, "engine": f"transformers:{settings.translation_model}", "chunks": len(out)}


def _batch_sentences(text: str, batch_size: int = 6) -> list[list[str]]:
    sents = split_sentences(text)
    return [sents[i : i + batch_size] for i in range(0, len(sents), batch_size)]


def _no_grad():
    from contextlib import nullcontext

    try:
        import torch

        return torch.no_grad()
    except ImportError:  # pragma: no cover
        return nullcontext()
