# Database schema

SQLAlchemy models live in `backend/app/models`. SQLite is used for development (tables are created automatically);
for PostgreSQL run `alembic upgrade head` (initial migration `backend/alembic/versions/0001_initial_schema.py`).
`alembic check` reports no drift between the models and the migration.

```
users ─┬─< documents ─┬─< document_pages
       │              ├─< document_chunks
       │              ├─< summaries
       │              ├─< extracted_entities
       │              ├─< document_categories
       │              ├─< processing_history
       │              └─< generated_reports
       ├─< chat_sessions ─< chat_messages
       ├─< document_comparisons (document_a_id, document_b_id)
       └─< revoked_tokens (by jti)
```

| Table | Key columns |
|---|---|
| `users` | `id`, `email` (unique), `full_name`, `hashed_password`, `is_active`, `preferred_language`, timestamps |
| `revoked_tokens` | `jti` (PK), `expires_at` — logged-out JWTs |
| `documents` | `user_id`, `filename`, `stored_name` (random on disk), `file_type`, `mime_type`, `file_size`, `sha256`, `page_count`, `word_count`, `language`, `status` (`processing`/`processed`/`failed`), `error_message`, `ocr_used`, `extraction_info` (JSON), `keywords` (JSON) |
| `document_pages` | `document_id`, `page_number`, `text`, `extraction_method` (`text`/`ocr`), `ocr_confidence`, `estimated_pagination` (true for DOCX/TXT where pages are estimated) |
| `document_chunks` | `document_id`, `user_id`, `chunk_index`, `page_number`, `section`, `text`, `char_count` |
| `summaries` | `document_id`, `user_id`, `summary_type`, `length`, `language`, `content`, `bullets`/`sections` (JSON), `engine`, `meta` (JSON: chunks, passes, sentences covered, notes) |
| `extracted_entities` | `document_id`, `user_id`, `category`, `text`, `occurrences`, `pages` (JSON), `confidence`, `method`, `context` |
| `document_categories` | `document_id`, `user_id`, `category`, `confidence`, `uncertain`, `candidates` (JSON), `method` |
| `document_comparisons` | `user_id`, `document_a_id`, `document_b_id`, `similarity`, `summary`, `result` (JSON) |
| `chat_sessions` | `user_id`, `title`, `document_ids` (JSON), timestamps |
| `chat_messages` | `session_id`, `role`, `content`, `sources` (JSON), `grounded`, `engine` |
| `generated_reports` | `user_id`, `document_id`, `title`, `format`, `file_name`, `file_size` |
| `processing_history` | `user_id`, `document_id`, `stage`, `status`, `duration_ms`, `message` |

Deleting a document removes its rows (cascade), the uploaded file, the vector file and generated reports for it.
Vectors are **not** stored in the database: `data/vectors/<user_id>/<document_id>.npz`.
