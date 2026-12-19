# Setup guide

## Requirements

* Python 3.11+ and Node.js 20+ (22 tested)
* Optional: Tesseract OCR (`apt install tesseract-ocr` / `brew install tesseract`) – otherwise RapidOCR is used
* Optional: PostgreSQL 14+ (SQLite is used by default)
* Optional: ~6 GB disk and internet access for the ML stack and model weights

## 1. Backend

```bash
cd backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt                          # core app, lightweight engines
# RapidOCR installs the GUI build of OpenCV, which needs libGL. On a headless server swap it:
pip uninstall -y opencv-python && pip install --no-deps opencv-python-headless
# optional – transformer models (CPU torch is enough):
pip install -r requirements-ml.txt
cp ../.env.example .env                                  # then set SECRET_KEY
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Open http://localhost:8000/docs. With SQLite the tables are created at start-up.

### PostgreSQL

```bash
createdb nexalingo
# .env: DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/nexalingo
alembic upgrade head
```

### Models

With `AI_MODE=auto` models are downloaded from the Hugging Face hub on first use (cached in `~/.cache/huggingface`).
To pre-download, run `python ../scripts/verify_real_models.py`. Without internet, pre-download on another machine, copy the
cache folder and set `HF_HUB_OFFLINE=1`. For better entity recognition install spaCy's model:
`python -m spacy download en_core_web_sm`.

## 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env        # optional; the dev server proxies /api to http://127.0.0.1:8000
npm run dev                 # http://localhost:5173
```

`npm run build` creates `frontend/dist` (typechecks first). Set `VITE_API_BASE_URL` if the API is on another origin and add
that origin to `CORS_ORIGINS`.

## 3. Tests

```bash
cd backend && python -m pytest tests -q               # 63 tests, lightweight mode, no network
cd backend && python -m pytest tests/test_models_integration.py   # needs requirements-ml.txt
cd frontend && npm run typecheck && npm test
```

## 4. Try it with the sample files

Register in the UI, then upload the files in `samples/` (a PDF, a DOCX, two text files that differ in a few facts for the
comparison page, an invoice, and a PNG scan for OCR).

## 5. Production notes

* Use PostgreSQL, a strong `SECRET_KEY`, `ENVIRONMENT=production`, HTTPS, and restrict `CORS_ORIGINS`.
* Run uvicorn/gunicorn behind a reverse proxy; the in-process rate limiter is per instance (use a shared store for multiple replicas).
* Document processing runs in FastAPI background tasks (in-process). For heavy workloads move it to a worker queue.
* Back up `uploads/`, `data/` and the database together.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `ImportError: libGL.so.1` | Replace `opencv-python` with `opencv-python-headless` (see step 1). |
| Upload of an image/scan fails with an OCR message | Install Tesseract or make sure `rapidocr-onnxruntime` is installed. |
| Summaries say "Extractive fallback" | Transformer models are not loaded – install `requirements-ml.txt` and make the hub reachable; check Settings → AI engines. |
| Translation returns 503 | NLLB cannot be loaded (no torch/transformers, no network, or too little RAM). |
| 429 responses | Rate limit; adjust `RATE_LIMIT_PER_MINUTE`. |
