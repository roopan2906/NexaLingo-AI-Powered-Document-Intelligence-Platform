# Architecture

NexaLingo is a three-tier application: a React single-page app, a FastAPI service, and a relational database plus
file storage. All AI work runs inside the API process (no external AI API is called).

```
┌────────────────────┐   HTTPS/JSON    ┌──────────────────────────────────────────────┐
│ React + Vite (SPA) │ ──────────────▶ │ FastAPI  (app/main.py)                       │
│ Tailwind, Recharts │  Bearer JWT     │  middleware: CORS · rate limit · req logging │
└────────────────────┘                 │  api/ ──▶ services/ ──▶ repositories/ ──▶ DB │
                                       └───────┬───────────────┬──────────────┬───────┘
                                               │               │              │
                                  PostgreSQL / SQLite   uploads/<user_id>/   data/vectors/<user_id>/<doc>.npz
                                  (SQLAlchemy, Alembic)  (random file names)  data/reports/
```

## Backend layers (`backend/app`)

| Layer | Responsibility |
|---|---|
| `api/` | Thin HTTP routers: validate input (Pydantic), resolve the current user, call services, shape responses. |
| `schemas/` | Pydantic request/response models. |
| `services/` | All business logic and AI (see below). No HTTP types. |
| `repositories/` | Ownership-checked data access. A document that belongs to another user is indistinguishable from a missing one (404). A document that is not processed yet gives 409. |
| `models/` | SQLAlchemy ORM models. |
| `middleware/` | Per-IP sliding-window rate limiter (stricter for `/api/auth`), request logging with request ids, JSON error handlers that never echo internal paths or stack traces. |
| `utils/` | Password hashing (bcrypt) and JWT, magic-byte file validation, text/sentence utilities. |

## Services

| Service | What it does |
|---|---|
| `document_extractor`, `ocr_service` | PDF (PyMuPDF), DOCX, TXT, image text. Pages with no text layer and image files go through OCR: Tesseract when the binary exists, otherwise RapidOCR (ONNX). Missing OCR gives a clear error, never silent empty text. |
| `chunker` | Sentence-aware chunks (~900 chars, 150 overlap) that remember page number and section heading. Sections never overlap each other. |
| `embedding_service`, `vector_store` | Sentence-Transformers embeddings when available, else a hashing bag-of-words fallback. Vectors are stored per user as NumPy `.npz` (cosine search). The engine name is stored with every vector file; if the engine changes, the index is rebuilt. |
| `rag_service` | Retrieve top-k chunks for the selected documents, decide whether there is evidence (overlap/score thresholds), answer with a generator model or extractively, and return sources (document, page, section, excerpt). When there is no evidence it answers "I could not find that information". Date/amount questions are answered from extracted entities, and computed totals are labelled as computed. |
| `summarizer` | Six summary types. Sentences are never dropped: input is split to the model's token window, each chunk is summarised and the partial summaries are merged (map-reduce, extra passes when needed). Without the transformer model an extractive centroid summariser is used and the response says so. |
| `entity_extractor` | Regex (emails, phones, dates, money, percentages), optional spaCy / transformer NER, and a documented heuristic for people/organisations/locations. Each entity has confidence, method and page numbers. |
| `keyword_extractor`, `classifier`, `action_items` | TF-IDF keywords, key phrases and topics (NMF); classification with an "Unknown" outcome and an uncertainty flag; action items flagged `extracted` vs `inferred`. |
| `translation_service` | Language detection and NLLB translation for en, ta, hi, fr, de, ja. No fallback exists, so the API returns 503 when the model is not available. |
| `comparison_service` | Deterministic: difflib alignment, TF-IDF cosine similarity, numeric and entity set differences, section differences. |
| `report_generator` | PDF (ReportLab), DOCX, TXT, JSON, CSV reports. CSV cells that start with `= + - @` are neutralised against spreadsheet formula injection. |
| `model_registry` | Lazy, one-model-at-a-time loading, failure caching (a missing model is not retried on every request), real HTTPS probe of the hub so offline machines fall back immediately. |
| `pipeline` | Upload → validate → extract → chunk → index → entities/keywords/classification, with a per-stage `processing_history` row. |

## Request flow: upload

1. `POST /api/documents/upload` checks the extension, size and the file's magic bytes, stores it under a random name in `uploads/<user_id>/`, creates a `documents` row (`status=processing`) and returns immediately.
2. A background task runs the pipeline and updates `status` to `processed` or `failed` (with a safe message).
3. The UI polls `/api/documents` while any document is processing.

## Request flow: chat

`POST /api/chat/ask` → ownership check of every selected document → `ensure_indexed` → retrieve → evidence check →
answer → persist the user and assistant messages (with sources) in `chat_sessions` / `chat_messages`.

## Security model

* Passwords are hashed with bcrypt; JWTs carry a `jti`; logout stores the `jti` in `revoked_tokens`.
* Every table that holds user content has a `user_id`; every query filters on it. Vector files live in per-user directories.
* Uploaded files are never served from a static path; downloads go through an authenticated endpoint.
* Errors returned to clients are generic; details go to the server log only.
* Secrets come from environment variables (`.env` is git-ignored).

## Frontend (`frontend/src`)

`pages/` (one per sidebar item plus Login/Register/Document detail), `components/` (UI kit, charts, document pickers),
`context/` (auth, theme, toasts), `services/api.ts` (one typed Axios client; JWT interceptor; central error messages),
`hooks/useDocuments.ts` (polling while documents process), `layouts/AppLayout.tsx` (sidebar, mobile drawer, dark-mode switch).
