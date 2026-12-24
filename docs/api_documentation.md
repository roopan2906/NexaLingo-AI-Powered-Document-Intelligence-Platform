# API documentation

Interactive OpenAPI docs are served by FastAPI at `http://localhost:8000/docs` (Swagger) and `/redoc`.
All endpoints except `register`, `login` and `health` require `Authorization: Bearer <token>`.

Errors are JSON: `{"detail": "human readable message"}` with status 400 (bad input), 401, 404 (missing **or not yours**),
409 (document not processed yet), 413 (too large), 415 (unsupported type), 422 (validation), 429 (rate limit),
503 (required model unavailable). Internal paths and stack traces are never returned.

| Method & path | Purpose |
|---|---|
| `POST /api/auth/register` | `{email, full_name, password}` → `{access_token, user}` (password ≥ 8 chars with a letter and a digit) |
| `POST /api/auth/login` | `{email, password}` → `{access_token, user}` |
| `POST /api/auth/logout` | Revokes the current token |
| `GET/PATCH /api/auth/me` | Profile; PATCH accepts `full_name`, `preferred_language`, and `current_password`+`new_password` |
| `POST /api/documents/upload` | multipart field `files` (repeatable) (pdf, docx, txt, png, jpg; ≤ 25 MB; ≤ 10 files). Returns uploaded items and per-file errors |
| `GET /api/documents` | List with `q`, `status`, `file_type`, `category`, `sort`, `page`, `page_size` |
| `GET /api/documents/{id}` | Detail (counts, extraction info) |
| `GET /api/documents/{id}/text` | Extracted text by page |
| `GET /api/documents/{id}/download` | Original file |
| `POST /api/documents/{id}/process` | Re-run the pipeline |
| `DELETE /api/documents/{id}` | Delete document, file, vectors, derived data |
| `POST /api/summarization/generate` | `{document_id, summary_type: short|detailed|executive|bullets|chapter_wise|key_findings, length: short|medium|long, language?}` |
| `GET /api/summarization/{document_id}` | Summary history |
| `POST /api/chat/ask` | `{question, document_ids[], session_id?}` → user + assistant messages; assistant has `sources[] {document_name, page, section, excerpt, score}` and `grounded` |
| `GET /api/chat/sessions`, `GET /api/chat/sessions/{id}`, `DELETE /api/chat/session/{id}`, `GET /api/chat/history/{document_id}`, `GET /api/chat/suggestions` | Conversation management |
| `POST /api/extraction/entities` / `keywords` / `action-items` | `{document_id}` |
| `GET /api/extraction/{document_id}/export?format=csv|json` | Entity export |
| `POST /api/classification/predict` | `{document_id}` → category, confidence, `uncertain`, candidates, method |
| `POST /api/search/semantic` | `{query, mode: semantic|keyword, top_k, document_name?, category?, file_type?, uploaded_after?, uploaded_before?}` |
| `POST /api/comparison/compare` | `{document_a_id, document_b_id}`; `GET /api/comparison/history`, `GET /api/comparison/{id}` |
| `GET /api/translation/languages`, `POST /api/translation/detect`, `POST /api/translation/translate` | Languages en, ta, hi, fr, de, ja. `translate` returns 503 when NLLB is unavailable |
| `POST /api/reports/generate` | `{document_id, format: pdf|docx|txt|json|csv}`; `GET /api/reports`, `GET /api/reports/{id}/download`, `DELETE /api/reports/{id}` |
| `GET /api/dashboard/overview`, `GET /api/dashboard/analytics?days=30` | Aggregates computed from the database for the current user |
| `GET /api/system/status` | Which engines are active (OCR, vector backend, each model: loaded / not loaded / unavailable) and the fallbacks in use |
| `GET /api/health` | Liveness |

Example:

```bash
TOKEN=$(curl -s localhost:8000/api/auth/login -H 'content-type: application/json' \
  -d '{"email":"you@example.com","password":"Passw0rdX1"}' | python -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s localhost:8000/api/documents/upload -H "Authorization: Bearer $TOKEN" -F "files=@samples/project_phoenix_report.pdf"
curl -s localhost:8000/api/chat/ask -H "Authorization: Bearer $TOKEN" -H 'content-type: application/json' \
  -d '{"question":"What is the budget?","document_ids":[1]}'
```
