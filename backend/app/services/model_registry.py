"""Lazy, cached loading of Hugging Face models with graceful degradation.

Only one instance of each model is ever loaded, and models are loaded the first time a feature needs
them. If a model cannot be loaded (no network, weights not cached, torch missing, out of memory ...)
the failure is cached for a few minutes and callers fall back to lightweight engines. Nothing here
ever downloads silently when ``HF_ALLOW_DOWNLOAD=false``.
"""
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from app.config import settings

logger = logging.getLogger("nexalingo.models")
RETRY_AFTER_SECONDS = 300


class ModelUnavailable(RuntimeError):
    """Raised when a transformer model is required but cannot be provided."""


@dataclass
class ModelState:
    name: str
    task: str
    loaded: bool = False
    error: str | None = None
    failed_at: float = 0.0
    obj: Any = None
    load_seconds: float = 0.0
    device: str = "cpu"


@dataclass
class _Registry:
    states: dict[str, ModelState] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)
    _hub_reachable: tuple[float, bool] | None = None

    # ---------------------------------------------------------------- helpers
    def hub_reachable(self) -> bool:
        now = time.time()
        if self._hub_reachable and now - self._hub_reachable[0] < 120:
            return self._hub_reachable[1]
        try:  # a real HTTPS round-trip: TCP connect alone can succeed through filtering proxies
            import urllib.error
            import urllib.request

            urllib.request.urlopen(urllib.request.Request("https://huggingface.co", method="HEAD"), timeout=settings.hf_connect_timeout).close()
            ok = True
        except urllib.error.HTTPError:
            ok = True  # the server answered
        except Exception:  # noqa: BLE001 - URLError, ssl errors, timeouts ...
            ok = False
        self._hub_reachable = (now, ok)
        return ok

    def get(self, key: str, task: str, name: str, loader: Callable[[str, bool], Any]) -> Any | None:
        """Return a loaded model object, or None when unavailable (caller must fall back)."""
        if settings.ai_mode == "lightweight":
            return None
        with self.lock:
            st = self.states.get(key)
            if st and st.loaded:
                return st.obj
            if st and st.error and time.time() - st.failed_at < RETRY_AFTER_SECONDS:
                return None
            st = ModelState(name=name, task=task)
            self.states[key] = st
            start = time.time()
            try:
                try:
                    obj = loader(name, True)  # local cache only
                except Exception:
                    if not settings.hf_allow_download:
                        raise
                    if not self.hub_reachable():
                        raise ModelUnavailable("huggingface.co is not reachable and the model is not in the local cache")
                    obj = loader(name, False)
                st.obj, st.loaded = obj, True
                st.load_seconds = time.time() - start
                logger.info("Loaded %s model %s in %.1fs", task, name, st.load_seconds)
                return obj
            except Exception as exc:  # noqa: BLE001 - any failure means "fall back"
                st.error = _short(exc)
                st.failed_at = time.time()
                logger.warning("Model %s (%s) unavailable: %s", name, task, st.error)
                return None

    def status(self) -> list[dict]:
        return [
            {"key": k, "name": s.name, "task": s.task, "loaded": s.loaded, "error": s.error, "load_seconds": round(s.load_seconds, 1)}
            for k, s in self.states.items()
        ]

    def reset(self) -> None:
        with self.lock:
            self.states.clear()
            self._hub_reachable = None


def _short(exc: Exception) -> str:
    msg = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
    return f"{exc.__class__.__name__}: {msg[:200]}"


registry = _Registry()


def transformers_installed() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("transformers") is not None and importlib.util.find_spec("torch") is not None
    except Exception:  # noqa: BLE001
        return False


def sentence_transformers_installed() -> bool:
    import importlib.util

    return importlib.util.find_spec("sentence_transformers") is not None and transformers_installed()


def _device() -> str:
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:  # noqa: BLE001
        return "cpu"


# ------------------------------------------------------------------ loaders
def load_summarizer():
    def loader(name: str, local_only: bool):
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        tok = AutoTokenizer.from_pretrained(name, local_files_only=local_only)
        model = AutoModelForSeq2SeqLM.from_pretrained(name, local_files_only=local_only).to(_device()).eval()
        return tok, model

    if not transformers_installed():
        return None
    return registry.get("summarizer", "summarization", settings.summarizer_model, loader)


def load_qa_generator():
    def loader(name: str, local_only: bool):
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        tok = AutoTokenizer.from_pretrained(name, local_files_only=local_only)
        model = AutoModelForSeq2SeqLM.from_pretrained(name, local_files_only=local_only).to(_device()).eval()
        return tok, model

    if not transformers_installed():
        return None
    return registry.get("qa", "text2text-generation", settings.qa_model, loader)


def load_embedder():
    def loader(name: str, local_only: bool):
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(name, device=_device(), local_files_only=local_only)

    if not sentence_transformers_installed():
        return None
    return registry.get("embedder", "embeddings", settings.embedding_model, loader)


def load_zero_shot():
    if not transformers_installed():
        return None
    return registry.get("zero_shot", "zero-shot-classification", settings.zero_shot_model, _zero_shot_loader)


def _zero_shot_loader(name: str, local_only: bool):
    from transformers import AutoModelForSequenceClassification, AutoTokenizer, pipeline

    tok = AutoTokenizer.from_pretrained(name, local_files_only=local_only)
    model = AutoModelForSequenceClassification.from_pretrained(name, local_files_only=local_only)
    return pipeline("zero-shot-classification", model=model, tokenizer=tok, device=0 if _device() == "cuda" else -1)


def load_ner():
    def loader(name: str, local_only: bool):
        from transformers import AutoModelForTokenClassification, AutoTokenizer, pipeline

        tok = AutoTokenizer.from_pretrained(name, local_files_only=local_only)
        model = AutoModelForTokenClassification.from_pretrained(name, local_files_only=local_only)
        return pipeline("token-classification", model=model, tokenizer=tok, aggregation_strategy="simple", device=0 if _device() == "cuda" else -1)

    if not transformers_installed():
        return None
    return registry.get("ner", "token-classification", settings.ner_model, loader)


def load_translator():
    def loader(name: str, local_only: bool):
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

        tok = AutoTokenizer.from_pretrained(name, local_files_only=local_only)
        model = AutoModelForSeq2SeqLM.from_pretrained(name, local_files_only=local_only).to(_device()).eval()
        return tok, model

    if not transformers_installed():
        return None
    return registry.get("translator", "translation", settings.translation_model, loader)
