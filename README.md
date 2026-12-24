# NexaLingo – AI-Powered Document Intelligence Platform

Upload PDFs, Word files, text files and scans, then **summarise, search, question, compare and extract** information from
them – with page-level sources, a "not found" answer instead of guessing, and per-user data isolation.

![Dashboard](screenshots/19-dashboard.png)

> **Status – read this first.** Everything below was built, run and tested end to end. The development sandbox could not reach
> huggingface.co, so the app was exercised through its documented lightweight engines (extractive summaries, lexical search,
> rule-based classification, heuristic NER, RapidOCR). The transformer code paths are tested against a locally built toy model;
> **the real pretrained checkpoints have not been run yet.** Use `scripts/verify_real_models.py` on a machine with internet.
> Details in [docs/model_documentation.md](docs/model_documentation.md). No accuracy or speed figures are claimed.

## Table of contents

1. [Overview](#1-overview) · 2. [Features](#2-features) · 3. [Screenshots](#3-screenshots) · 4. [Tech stack](#4-tech-stack) ·
5. [Architecture](#5-architecture) · 6. [Project structure](#6-project-structure) · 7. [AI models and fallbacks](#7-ai-models-and-fallbacks) ·
8. [Installation](#8-installation) · 9. [Configuration](#9-configuration) · 10. [Running the app](#10-running-the-app) ·
11. [Database and migrations](#11-database-and-migrations) · 12. [API overview](#12-api-overview) · 13. [Usage walkthrough](#13-usage-walkthrough) ·
14. [Multilingual support](#14-multilingual-support) · 15. [Security and privacy](#15-security-and-privacy) · 16. [Testing](#16-testing) ·
17. [Verifying the real models](#17-verifying-the-real-models) · 18. [Performance and hardware](#18-performance-and-hardware) ·
19. [Known limitations](#19-known-limitations) · 20. [Troubleshooting](#20-troubleshooting) · 21. [Roadmap](#21-roadmap) ·
22. [Contributing](#22-contributing) · 23. [License](#23-license)

## 1. Overview

NexaLingo is a full-stack document-intelligence app: a FastAPI backend with a document pipeline (extraction, OCR, chunking,
vector indexing, analysis) and a React single-page UI. It is designed for a professional portfolio: real persistence, real
authentication, real tests, and honest handling of what AI can and cannot do.

## 2. Features

| Module | What it does |
|---|---|
| Auth | Register/login with bcrypt + JWT, logout with token revocation, profile and password change |
| Upload & extraction | PDF, DOCX, TXT, PNG, JPG; magic-byte validation; OCR for scans and images; page tracking; background processing with status |
| AI summarizer | Short, detailed, executive, bullet, chapter-wise and key-findings summaries at three lengths; whole document covered (chunked map-reduce); engine named in every result |
| Chat with documents | Retrieval-augmented answers with source excerpts and page numbers across one or many documents; says it could not find the answer when evidence is missing; sessions and history |
| Smart search | Semantic or keyword search over all your documents with filters (name, category, type, dates) and highlighted passages |
| Comparison | Deterministic sentence alignment (difflib), TF-IDF similarity, numeric/entity/section differences, side-by-side highlighted view |
| Extraction | Entities (people, organisations, places, dates, emails, phones, money, percentages, technical terms) with confidence and method; CSV/JSON export; keywords, key phrases, topics; action items and deadlines marked *extracted* or *inferred*; classification with an *Unknown* outcome |
| Multilingual | English, Tamil, Hindi, French, German, Japanese: language detection, translation of documents, summaries in another language |
| Insights | Dashboard and analytics computed from real database rows, with empty states |
| Reports | Generate PDF, DOCX, TXT, JSON or CSV reports and re-download them later |
| Document management | Search, filter, sort, paginate, view extracted text, re-process, download, delete (removes files and vectors) |
| UX | Light/dark mode, responsive layout with mobile drawer, loading/empty/error states, toasts |

## 3. Screenshots

Captured from the running app by `scripts/capture_screenshots.mjs` (real upload, real answers; nothing mocked).

| | |
|---|---|
| ![Upload](screenshots/06-upload-done.png) **Upload & processing** | ![Documents](screenshots/07-documents.png) **My documents** |
| ![Summarizer](screenshots/09-summarizer.png) **Summarizer** (note the explicit "Extractive fallback" label) | ![Chat](screenshots/10-chat.png) **Chat with sources, and a "not found" answer** |
| ![Search](screenshots/11-search.png) **Smart search** | ![Comparison](screenshots/12-comparison.png) **Comparison** |
| ![Entities](screenshots/13-extraction-entities.png) **Entity extraction** | ![Actions](screenshots/14-extraction-actions.png) **Action items** |
| ![Insights](screenshots/16-insights.png) **Insights** | ![Reports](screenshots/17-reports.png) **Reports** |
| ![Dark](screenshots/20-dashboard-dark.png) **Dark mode** | ![Settings](screenshots/18-settings.png) **Settings – engine status** |

More in [`screenshots/`](screenshots) (login, register, empty states, document detail, classification, mobile).

## 4. Tech stack

* **Frontend:** React 18, Vite, TypeScript, Tailwind CSS, Lucide icons, Axios, React Router, Recharts, Vitest + Testing Library
* **Backend:** FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2, Alembic, PostgreSQL (SQLite fallback for development)
* **AI/NLP:** Hugging Face Transformers, PyTorch, Sentence-Transformers, NLTK, scikit-learn, spaCy (optional), NumPy vector store (cosine)
* **Documents:** PyMuPDF, python-docx, Tesseract/pytesseract (RapidOCR fallback), Pillow, ReportLab
* **Auth:** JWT (PyJWT, tokens carry a `jti` for revocation), bcrypt

## 5. Architecture

```
React SPA ──JWT──▶ FastAPI (api → services → repositories → SQLAlchemy) ──▶ PostgreSQL/SQLite
                              │                                         └▶ uploads/<user>/ · data/vectors/<user>/ · data/reports/
                              └▶ model_registry (lazy, one heavy model at a time, cached failures, lightweight fallbacks)
```

Full description: [docs/architecture.md](docs/architecture.md). Schema: [docs/database_schema.md](docs/database_schema.md).

## 6. Project structure

```
backend/
  app/{api,services,models,schemas,repositories,utils,middleware}/  main.py config.py database.py
  alembic/ (env.py, versions/0001_initial_schema.py)   tests/   requirements*.txt
frontend/src/{pages,components,layouts,context,hooks,services,utils,types,test}
docs/       architecture · api_documentation · database_schema · model_documentation · setup_guide
samples/    small documents used by the walkthrough and the screenshots
scripts/    verify_real_models.py · capture_screenshots.mjs
screenshots/  .env.example  LICENSE  .github/workflows/ci.yml
```

## 7. AI models and fallbacks

| Task | Primary | Fallback (always labelled in the UI) |
|---|---|---|
| Summaries | `sshleifer/distilbart-cnn-12-6` | extractive centroid |
| Chat answers | `google/flan-t5-base` | extractive sentences from retrieved chunks |
| Embeddings | `all-MiniLM-L6-v2` | hashing bag-of-words |
| Classification | zero-shot DistilBERT-MNLI | keyword rules + "Unknown" |
| NER | spaCy / `dslim/bert-base-NER` | regex + heuristics |
| Translation | `facebook/nllb-200-distilled-600M` | none (HTTP 503) |
| OCR | Tesseract | RapidOCR |

`AI_MODE=auto|transformers|lightweight` selects the policy. See [docs/model_documentation.md](docs/model_documentation.md).

## 8. Installation

```bash
git clone https://github.com/roopan2906/NexaLingo-AI-Powered-Document-Intelligence-Platform.git
cd NexaLingo-AI-Powered-Document-Intelligence-Platform

cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt            # lightweight engines (small)
pip install -r requirements-ml.txt         # optional: torch + transformers + sentence-transformers
cd ../frontend && npm install
```

Full instructions, PostgreSQL and troubleshooting: [docs/setup_guide.md](docs/setup_guide.md).

## 9. Configuration

Copy `.env.example` to `backend/.env`. Important variables: `SECRET_KEY`, `DATABASE_URL`, `AI_MODE`, model names,
`CORS_ORIGINS`, upload limits and rate limits. Secrets are never committed (`.env` is git-ignored).

## 10. Running the app

```bash
# terminal 1
cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload     # API docs: /docs
# terminal 2
cd frontend && npm run dev                                                  # http://localhost:5173
```

The dev server proxies `/api` to the backend, so no CORS setup is needed locally.

## 11. Database and migrations

SQLite is created automatically for development. For PostgreSQL set `DATABASE_URL` and run `alembic upgrade head` in `backend/`.

## 12. API overview

Around 40 endpoints under `/api` (auth, documents, summarization, chat, extraction, classification, search, comparison,
translation, reports, dashboard, system). Swagger UI at `/docs`. Reference: [docs/api_documentation.md](docs/api_documentation.md).

## 13. Usage walkthrough

1. Register and sign in.
2. **Upload** the files from `samples/` (the two `project_phoenix_*` text files differ in a few facts on purpose).
3. Open **My Documents** → a document to see extracted text, category, keywords.
4. **Chat**: ask "What is the budget of Project Phoenix?" (answer with sources and page) and "What is the weather in Paris tomorrow?" (not found).
5. **Comparison**: compare `project_phoenix_v1.docx` with `project_phoenix_v2.txt`.
6. **Extraction**: entities (export CSV/JSON), action items, classification.
7. **Reports**: generate a PDF. **Settings** shows which engines are active.

## 14. Multilingual support

UI and results are English-first. Documents in English, Tamil, Hindi, French, German and Japanese can be detected and translated
(NLLB) and summaries can be requested in another language. Translation needs the NLLB model; without it the API says so (503).

## 15. Security and privacy

bcrypt password hashing · JWT with revocation on logout · every query scoped to the authenticated user (other users' resources
return 404) · per-user vector stores · magic-byte upload validation, size and count limits, random on-disk names · rate limiting
(stricter on auth) · generic error messages (no paths or stack traces) · CSV formula-injection neutralisation · secrets from env.
Documents are processed locally; no document text is sent to a third-party AI API.

## 16. Testing

| Suite | Result in the last run |
|---|---|
| Backend (`cd backend && python -m pytest tests -q`) | **63 passed, 1 skipped** (lightweight mode, no network). The skip is the ML integration file when torch is absent |
| Backend ML integration (`tests/test_models_integration.py`, needs `requirements-ml.txt`) | 3 passed (tiny locally built BART; proves the code path, not model quality) |
| Frontend (`cd frontend && npm test`) | **20 passed** (file validation, error messages, auth forms, protected route, 11 nav items, theme toggle, chat sources / not-found / errors) |
| Type-check and production build | `npm run typecheck`, `npm run build` clean |
| Manual end-to-end (headless Chromium) | register → upload 5 files → all processed → every page visited; **0 console errors, 0 failed API calls** |

Backend tests cover isolation between users, upload validation, OCR (image and scanned PDF), RAG with sources and refusal, summaries,
entities, comparison, translation (mocked model), all five report formats, dashboard numbers and non-leaking errors.

## 17. Verifying the real models

```bash
cd backend && pip install -r requirements-ml.txt
AI_MODE=transformers python ../scripts/verify_real_models.py
```

Prints PASS/FAIL per model with the actual output for the sample document. In the offline development sandbox every row
reports FAIL (hub unreachable) – which is the intended, honest behaviour.

## 18. Performance and hardware

No benchmark numbers are published because none were measured on real models. CPU is sufficient; a GPU is used automatically if
PyTorch sees one. Budget ~4 GB RAM for summarisation + chat models and more for NLLB; models load lazily, one at a time.

## 19. Known limitations

* Real checkpoints unverified in the sandbox (see the status note).
* Heuristic NER misses names (e.g. "Priya Kumar" in the sample report); the lexical search fallback does not understand paraphrases.
* Classification rules label many ordinary business documents **Unknown** rather than guessing.
* Page numbers for DOCX/TXT are estimated. Handwriting OCR is unreliable.
* Translation has no fallback. Background processing is in-process (no queue). The rate limiter is per instance.

## 20. Troubleshooting

See the table in [docs/setup_guide.md](docs/setup_guide.md#troubleshooting) (libGL, OCR, extractive-fallback label, 503 translation, 429).

## 21. Roadmap

Worker queue for processing · pgvector/FAISS backend · spaCy model bundled in CI · OCR language packs for ta/hi/ja ·
refresh tokens · Docker Compose · evaluation set with measured retrieval/answer quality once real models are run.

## 22. Contributing

Fork, create a branch, add tests (`pytest`, `npm test`), keep `npm run typecheck` and the build clean, open a pull request.
Do not commit uploads, model weights, databases or `.env` files.

## 23. License

[MIT](LICENSE)
