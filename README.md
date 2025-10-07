# Quiz Admin MVP (FastAPI + Postgres + Redis/RQ)

Self-hosted MVP to upload a PDF, split to page images, generate 10 MCQs per page via Gemini, and store results in Postgres. Docker Compose runs everything.

## 1) Prereqs

- Docker Desktop (with Compose)
- A Gemini API Key in `.env` (see below)
- Windows with bash shell (Git Bash/WSL ok). Commands assume bash.

## 2) Setup

1. Copy env and fill your Gemini key

```bash
cp .env.example .env
printf '\nEdit .env and set GEMINI_API_KEY=...\n'
```

2. Build and start services

```bash
docker compose up --build -d
```

3. Apply database migrations

```bash
docker compose exec -T backend python -m app.migrate
```

4. Open the API docs

http://localhost:8000/docs

## 3) Typical Flow

1. POST /documents

   - form-data: file=<your.pdf>, title=<optional>
   - Response includes `id` and `job_id`

2. GET /documents

   - See your document and status (uploaded/processing/completed)

3. GET /documents/{id}

   - Lists pages and per-page status/errors

4. GET /pages/{pageId}/questions

   - Returns normalized questions and options

5. Retry a page
   - POST /pages/{pageId}/retry

## 4) Project Structure

- `app/main.py` FastAPI endpoints
- `app/jobs.py` RQ jobs (process_document, process_single_page)
- `app/pdf_utils.py` PDF→PNG (PyMuPDF)
- `app/llm.py` Gemini adapter
- `app/llm_schema.py` Pydantic strict schema
- `app/repo.py` Raw SQL helpers (psycopg)
- `app/db.py` Connection helpers
- `app/storage.py` Paths to data dirs
- `migrations/001_init.sql` DB schema

Data volumes (inside containers):

- PDFs: `/data/pdfs`
- Pages: `/data/pages/{docId}/page_0000.png`

## 5) Troubleshooting

- 500 on upload: ensure `.env` Postgres vars match docker-compose, and migrations ran.
- LLM errors/invalid JSON: see `llm_audit` table and worker logs (`docker compose logs -f worker`).
- No page images: confirm the PDF is readable; check container has PyMuPDF (already in requirements).
- Permission issues on Windows: Docker Desktop > Settings > Resources > File Sharing: allow this project folder.

## 6) Stop/Reset

```bash
docker compose down
# Remove volumes (DB/data)
docker compose down -v
```

## 7) Notes

- For MVP, per-page processing is sequential. You can parallelize by enqueueing each page in `process_document`.
- To switch to OpenAI later, replace `app/llm.py` but keep `PageQuizPayload` contract.
