from fastapi import APIRouter, Depends

from app.api.deps import get_current_user
from app.config import settings
from app.models import User
from app.services import model_registry, ocr_service, vector_store

router = APIRouter(prefix="/api/system", tags=["System"])


@router.get("/status")
def system_status(user: User = Depends(get_current_user)):
    """Which AI engines are active. Transformer models are loaded lazily, so 'not_loaded' is normal until first use."""
    states = {s["key"]: s for s in model_registry.registry.status()}

    def state(key, name):
        s = states.get(key)
        if settings.ai_mode == "lightweight":
            return {"model": name, "state": "disabled", "detail": "AI_MODE=lightweight"}
        if not model_registry.transformers_installed():
            return {"model": name, "state": "unavailable", "detail": "torch/transformers are not installed"}
        if s is None:
            return {"model": name, "state": "not_loaded", "detail": "Loads on first use"}
        return {"model": name, "state": "loaded" if s["loaded"] else "unavailable", "detail": s["error"]}

    return {
        "ai_mode": settings.ai_mode,
        "transformers_installed": model_registry.transformers_installed(),
        "models": {
            "summarizer": state("summarizer", settings.summarizer_model),
            "answer_generation": state("qa", settings.qa_model),
            "embeddings": state("embedder", settings.embedding_model),
            "zero_shot_classifier": state("zero_shot", settings.zero_shot_model),
            "ner": state("ner", settings.ner_model),
            "translation": state("translator", settings.translation_model),
        },
        "ocr_engine": ocr_service.available_engine(),
        "vector_backend": "faiss" if vector_store.HAS_FAISS else "numpy",
        "database": "sqlite" if settings.is_sqlite else "postgresql",
        "limits": {"max_upload_mb": settings.max_upload_mb, "allowed_extensions": sorted(settings.allowed_extension_set), "max_files_per_upload": settings.max_files_per_upload},
        "fallbacks": {
            "summarizer": "extractive-centroid", "answer_generation": "extractive sentences from retrieved chunks", "embeddings": "hashing-bow (lexical)",
            "classifier": "keyword-rules", "ner": "regex + heuristics", "translation": "none (returns 503)",
        },
    }
