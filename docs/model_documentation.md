# Model documentation

NexaLingo runs every model **locally** in the API process. Each task has a configured Hugging Face model and a
documented lightweight fallback, so the app stays usable on small machines or offline. The engine that produced
every result is stored with it and shown in the UI, and `GET /api/system/status` (Settings page) lists what is active.

| Task | Primary model (env var) | Fallback when the model cannot be loaded |
|---|---|---|
| Summarisation | `sshleifer/distilbart-cnn-12-6` (`SUMMARIZER_MODEL`), abstractive | Extractive centroid summariser (sentence selection, no generation) |
| Question answering (RAG answer) | `google/flan-t5-base` (`QA_MODEL`) | Extractive answer: best-scoring sentences of the retrieved chunks |
| Embeddings / semantic search | `sentence-transformers/all-MiniLM-L6-v2` (`EMBEDDING_MODEL`) | Hashing bag-of-words vectors (lexical, not semantic) |
| Classification | `typeform/distilbert-base-uncased-mnli` zero-shot (`ZERO_SHOT_MODEL`) | Keyword rules with confidence and an "Unknown" outcome |
| NER | spaCy `en_core_web_sm` or `dslim/bert-base-NER` (`NER_MODEL`) | Regex (emails, phones, dates, money, %) + capitalisation heuristics for names/orgs/places |
| Translation | `facebook/nllb-200-distilled-600M` (`TRANSLATION_MODEL`) | **None** – the endpoint returns 503 with an explanation |
| OCR | Tesseract (`pytesseract`) | RapidOCR (ONNX, models bundled in the pip package) |
| Keywords / topics | TF-IDF + NMF (scikit-learn), always | – |
| Comparison | difflib + TF-IDF cosine, always (no generative model) | – |

`AI_MODE` controls the policy: `auto` (use HF models when loadable, otherwise fall back), `transformers` (require them;
the API returns an explicit error instead of falling back), `lightweight` (never load transformer models; used by the test-suite).
Only one heavy model is held in memory at a time; a failed load is cached so it is not retried on every request.

## Long documents

Summarisation never truncates. The text is split at sentence boundaries into windows that fit the model's token limit,
each window is summarised, and the partial summaries are merged (further passes run if the merge is still too long).
The result's `meta` reports the number of chunks, passes and sentences covered. Key findings are always extractive
(sentences that contain results, figures or conclusions are quoted, not generated).

## Honest limitations

* **Real pretrained weights were not verified in the development sandbox**, because it could not reach huggingface.co.
  What *was* verified: (1) the whole application end to end through the lightweight fallbacks; (2) the transformers code
  paths (token-aware chunking, map-reduce generation, registry caching and failure caching) against a tiny BART model
  that the test-suite builds locally (`backend/tests/test_models_integration.py`). That proves the integration code, not the
  quality of the real checkpoints. **No accuracy figures are claimed anywhere in this project.**
* Run `scripts/verify_real_models.py` on a machine with internet access to check every real model on the sample document;
  it forces `AI_MODE=transformers`, so a model that fails to load is reported as FAIL instead of silently falling back.
* Heuristic NER is incomplete: for example, in the sample report it finds "Ravi Shankar" but not "Priya Kumar". Install spaCy's
  `en_core_web_sm` (or enable the BERT NER model) for better recall. Entities always show their confidence and method.
* The hashing-bow fallback matches words, not meaning: a paraphrased question may be answered "not found".
* Page numbers are exact for PDFs and images; for DOCX/TXT pagination is estimated and flagged (`estimated_pagination`).
* Heading detection is heuristic; a PDF with no blank lines between sections may merge a title into the first sentence.
* OCR quality depends on scan quality. RapidOCR reads clean printed text well; handwriting and low-resolution scans are unreliable.
* Language support: en, ta, hi, fr, de, ja. Detection (langdetect) is unreliable for very short texts. Keyword/NER/classification
  rules are tuned for English text.
* Disk/RAM (approximate, from the public model cards): distilbart ~1.2 GB, flan-t5-base ~1 GB, NLLB-600M ~2.5 GB, MiniLM ~90 MB.
  The sandbox used for development had 3 GB RAM, so loading several at once is not recommended (and is not done).
