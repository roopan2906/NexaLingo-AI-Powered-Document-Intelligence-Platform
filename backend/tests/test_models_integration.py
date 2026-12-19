"""Verifies the transformers code paths end-to-end with a tiny *locally built* model.

This checks our integration code (tokenizer-aware chunking, generation, registry caching, local loading).
It does NOT measure the quality of real pretrained weights - see docs/model_documentation.md and
scripts/verify_real_models.py for the check to run on a machine that can reach huggingface.co.
Skipped automatically when torch/transformers are not installed.
"""
import pytest

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")


@pytest.fixture(scope="module")
def tiny_bart(tmp_path_factory):
    from tokenizers import Tokenizer, models, pre_tokenizers, trainers
    from transformers import BartConfig, BartForConditionalGeneration, PreTrainedTokenizerFast

    corpus = ["project phoenix automates contract review with natural language processing and retrieval augmented generation " * 3] * 50
    tk = Tokenizer(models.WordLevel(unk_token="<unk>"))
    tk.pre_tokenizer = pre_tokenizers.Whitespace()
    tk.train_from_iterator(corpus, trainers.WordLevelTrainer(special_tokens=["<pad>", "<s>", "</s>", "<unk>"], vocab_size=500))
    fast = PreTrainedTokenizerFast(tokenizer_object=tk, pad_token="<pad>", bos_token="<s>", eos_token="</s>", unk_token="<unk>", model_max_length=128)
    cfg = BartConfig(vocab_size=fast.vocab_size, d_model=32, encoder_layers=1, decoder_layers=1, encoder_attention_heads=2, decoder_attention_heads=2,
                     encoder_ffn_dim=64, decoder_ffn_dim=64, max_position_embeddings=256, pad_token_id=0, bos_token_id=1, eos_token_id=2, decoder_start_token_id=2)
    model = BartForConditionalGeneration(cfg)
    path = tmp_path_factory.mktemp("tiny-bart")
    model.save_pretrained(path)
    fast.save_pretrained(path)
    return str(path)


def test_summarizer_transformers_path_runs_with_local_model(tiny_bart, monkeypatch):
    from app.config import settings
    from app.services import model_registry, summarizer

    monkeypatch.setattr(settings, "ai_mode", "transformers")
    monkeypatch.setattr(settings, "summarizer_model", tiny_bart)
    model_registry.registry.reset()
    text = " ".join("Project phoenix automates contract review with natural language processing." for _ in range(60))
    res = summarizer.summarize([(1, text)], "short", "short")
    assert res["engine"] == f"transformers:{tiny_bart}" and res["meta"]["abstractive"] is True
    assert res["meta"]["chunks"] >= 2 and res["meta"]["passes"] >= 2  # input exceeded the 128-token window -> map-reduce
    assert model_registry.registry.status()[0]["loaded"] is True
    model_registry.registry.reset()


def test_registry_reports_unavailable_model_and_caches_failure(monkeypatch):
    from app.config import settings
    from app.services import model_registry

    monkeypatch.setattr(settings, "ai_mode", "auto")
    monkeypatch.setattr(settings, "hf_allow_download", False)
    monkeypatch.setattr(settings, "summarizer_model", "definitely/not-a-real-model")
    model_registry.registry.reset()
    assert model_registry.load_summarizer() is None
    st = model_registry.registry.status()[0]
    assert st["loaded"] is False and st["error"]
    assert model_registry.load_summarizer() is None  # cached failure: no repeated load attempts
    model_registry.registry.reset()


def test_transformers_required_mode_raises_clean_error(monkeypatch):
    from app.config import settings
    from app.services import model_registry, summarizer

    monkeypatch.setattr(settings, "ai_mode", "transformers")
    monkeypatch.setattr(settings, "hf_allow_download", False)
    monkeypatch.setattr(settings, "summarizer_model", "definitely/not-a-real-model")
    model_registry.registry.reset()
    with pytest.raises(summarizer.SummarizationError, match="could not be loaded"):
        summarizer.summarize([(1, "A reasonably long sentence about documents and models. " * 6)], "short", "short")
    model_registry.registry.reset()
