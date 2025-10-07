# Quiz Admin MVP — Implementation Plan (FastAPI · PostgreSQL w/ raw SQL · Redis/RQ · Local Storage · Gemini → OpenAI-ready)

This document is crafted so you can ship a strict MVP quickly and then iterate with Cursor/GitHub Copilot. It includes architecture, DB schema, API contracts, worker pipeline, tasks, and step-by-step setup.

---

## 1) Goals & Scope (MVP)

- **Web app only**: Admin API (no players), no authentication.
- **Input**: upload a PDF.
- **Process**: split pages → send each page image to **Gemini** → receive strict JSON of 10 MCQs (A–D, one correct; difficulty mix 4/3/3).
- **Persist**: PostgreSQL using **raw SQL** (no ORM).
- **Storage**: local filesystem volumes (no S3/R2).
- **Asynch**: **Redis + RQ** worker jobs.
- **Self-hosted**: Docker Compose.
- **Future**: swap Gemini for OpenAI GPT-5 by replacing a single module (keep response schema).

---

## 2) High-level Architecture

```
Client (Admin) ──HTTP──> FastAPI (backend)
                          ├─ local storage: /data/pdfs (original), /data/pages/{docId}/ (images)
                          ├─ PostgreSQL: documents, document_pages, questions, question_options, llm_audit
                          └─ Redis+RQ: enqueue(doc), process(page)
Worker (RQ) <─────────────┘
  ├─ PDF → images (PyMuPDF)
  ├─ LLM call (Gemini, strict JSON)
  ├─ Validate JSON (Pydantic)
  └─ Persist (raw SQL)
```

**Why this shape?** Clear separation of concerns, easy to scale workers, simple volumes, minimal moving parts for MVP.

---

## 3) Tech Stack

- **Backend**: Python **FastAPI**, `uvicorn` (hot reload)
- **DB**: PostgreSQL 16, `psycopg` (raw SQL)
- **Queue/Worker**: Redis 7 + RQ
- **PDF → images**: PyMuPDF (`pymupdf`)
- **LLM**: Gemini now (`google-generativeai`), later OpenAI (drop-in replacement)
- **Containerization**: Docker Compose
- **Config**: `.env`

---

## 4) Data Model (SQL)

```sql
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE documents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  title TEXT,
  source_pdf_path TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'uploaded',   -- uploaded|processing|completed|failed
  total_pages INT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

DO $$ BEGIN
  CREATE TYPE difficulty AS ENUM ('easy','medium','hard');
EXCEPTION
  WHEN duplicate_object THEN null;
END $$;

CREATE TABLE document_pages (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page_index INT NOT NULL,
  image_path TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'queued',     -- queued|processing|completed|failed
  error TEXT,
  llm_model TEXT,
  token_usage JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (document_id, page_index)
);

CREATE TABLE questions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_page_id UUID NOT NULL REFERENCES document_pages(id) ON DELETE CASCADE,
  number_on_page INT NOT NULL,               -- 1..10
  prompt TEXT NOT NULL,
  difficulty difficulty NOT NULL,
  explanation TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE question_options (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  question_id UUID NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
  label CHAR(1) NOT NULL,                    -- A/B/C/D
  text TEXT NOT NULL,
  is_correct BOOLEAN NOT NULL DEFAULT FALSE,
  UNIQUE(question_id, label)
);

CREATE TABLE llm_audit (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_page_id UUID NOT NULL REFERENCES document_pages(id) ON DELETE CASCADE,
  request_payload JSONB NOT NULL,
  response_payload JSONB,
  status TEXT NOT NULL,                      -- sent|parsed|failed
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
```

---

## 5) API Endpoints (No Auth)

- `POST /documents`  
  - multipart: `file` (PDF), `title?`  
  - Saves PDF locally, inserts `documents` row, **enqueues** processing job.  
  - **Response**: `{ id, status: "queued", job_id }`

- `POST /documents/{id}/ingest` — Re-enqueue full document.

- `GET /documents` — List documents.

- `GET /documents/{id}` — Document row + **document_pages** list.

- `POST /pages/{pageId}/retry` — Reprocess one page.

- `GET /pages/{pageId}/image` — Returns rendered page image (PNG).

- `GET /pages/{pageId}/questions` — Returns normalized questions + options.

**Contract for questions (response excerpt):**
```json
[
  {
    "question": {
      "id": "UUID",
      "document_page_id": "UUID",
      "number_on_page": 1,
      "prompt": "…",
      "difficulty": "easy",
      "explanation": "…"
    },
    "options": [
      {"label":"A","text":"…","is_correct":false},
      {"label":"B","text":"…","is_correct":true},
      {"label":"C","text":"…","is_correct":false},
      {"label":"D","text":"…","is_correct":false}
    ]
  }
]
```

---

## 6) LLM Response Schema (Pydantic)

```py
class Option(BaseModel):
    label: Literal["A","B","C","D"]
    text: str
    isCorrect: bool

class Question(BaseModel):
    numberOnPage: int = Field(ge=1, le=10)
    prompt: str
    difficulty: Literal["easy","medium","hard"]
    options: List[Option]  # exactly 4, one isCorrect=True
    explanation: str

class PageQuizPayload(BaseModel):
    pageId: str
    questions: List[Question]  # exactly 10 (1..10)
```

**Validation rules**:  
- 10 questions with numbers 1..10 exactly once.  
- Options labels must be `["A","B","C","D"]` in order; exactly one correct.  
- Difficulty distribution: enforce in prompt and optionally check in worker (4/3/3).

---

## 7) Prompt (Gemini)

```
You will receive a single textbook page as an image.
Create exactly 10 multiple-choice questions based ONLY on the visible text on that page.

Rules:
- Each question has 4 options labeled A, B, C, D.
- Exactly ONE option is correct.
- Provide a short explanation for the correct answer.
- Difficulty distribution: 4 easy, 3 medium, 3 hard.
- Output JSON strictly following the schema below.
- Return ONLY JSON. No markdown.

JSON schema:
{
  "pageId": "<string supplied by caller>",
  "questions": [
    { "numberOnPage": 1, "prompt": "string", "difficulty": "easy|medium|hard",
      "options": [
        {"label":"A","text":"string","isCorrect":false},
        {"label":"B","text":"string","isCorrect":true},
        {"label":"C","text":"string","isCorrect":false},
        {"label":"D","text":"string","isCorrect":false}
      ],
      "explanation": "string"
    }
    // ... 2..10
  ]
}
```

---

## 8) Worker Pipeline (RQ)

**Queues**: `process`  
- **process_document(docId)**  
  1. Update `documents.status='processing'`.  
  2. PDF → images (PNG) into `/data/pages/{docId}/page_XXXX.png`.  
  3. Upsert `document_pages` rows.  
  4. For MVP: call **process_single_page(pageId)** sequentially (or enqueue per-page if you want parallelism).  
  5. After all pages processed → set `documents.status='completed'` and `total_pages`.

- **process_single_page(pageId)**  
  1. Load page image bytes.  
  2. **Call Gemini** with prompt + image (multimodal).  
  3. Parse/validate with Pydantic (`PageQuizPayload`).  
  4. Insert `questions` and `question_options`.  
  5. Update `document_pages.status='completed'`.  
  6. On error: mark `failed`, store error and audit payloads.

> **Note**: You can easily switch to parallel per-page jobs by pushing each to RQ instead of sequential calls. Keep a concurrency of ~3–6 to respect rate limits.

---

## 9) Storage Layout (Local)

```
/data
  /pdfs          # original uploads
  /pages/{docId}/page_0000.png
                 page_0001.png
                 ...
```

Use Docker volume `data:` for persistence.

---

## 10) Environment & Config

`.env.example`
```
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
POSTGRES_DB=quizdb
POSTGRES_USER=quizuser
POSTGRES_PASSWORD=quizpass
REDIS_URL=redis://redis:6379/0
DATA_DIR=/data
PDF_DIR=/data/pdfs
PAGE_DIR=/data/pages
GEMINI_API_KEY=your_gemini_key_here
GEMINI_MODEL=gemini-1.5-pro-latest
# OPENAI_API_KEY=your_openai_key_here
# OPENAI_MODEL=gpt-5-large
```

---

## 11) Docker Compose (Services)

- **postgres** (16) – exposed on 5432, volume `pgdata:`
- **redis** (7-alpine) – exposed on 6379
- **backend** — FastAPI with hot reload (port 8000)
- **worker** — RQ worker, consumes from `process` queue
- **volumes** — `pgdata:`, `data:`

> Initialize DB with the migration file after services come up.

---

## 12) Step-by-Step Setup

1. **Create project + env**
   - Copy `.env.example` → `.env`
2. **Run stack**
   - `docker compose up --build`
3. **Run migration**
   - `docker compose exec -T postgres psql -U $POSTGRES_USER -d $POSTGRES_DB -f /app/migrations/001_init.sql`
4. **Smoke test**
   - Open `http://localhost:8000/docs`
   - `POST /documents` with a small PDF
   - `GET /documents` and `GET /documents/{id}` to watch page statuses
   - `GET /pages/{pageId}/questions` to confirm MCQs

---

## 13) Implementation Order (for Cursor/Copilot)

- [ ] Create base FastAPI `main.py` with endpoints (stubs).  
- [ ] Implement file upload handler → save PDF to `/data/pdfs`.  
- [ ] Add Redis + RQ connection; enqueue `process_document`.  
- [ ] Implement `pdf_to_images` via PyMuPDF.  
- [ ] Implement `llm_schema.py` (Pydantic) + `llm.py` (Gemini adapter).  
- [ ] Write raw SQL functions: insert doc/page, insert question/option, set statuses.  
- [ ] Implement worker jobs for document + page.  
- [ ] Implement queries for listing documents/pages and fetching questions.  
- [ ] Add `llm_audit` inserts.  
- [ ] Happy-path end-to-end test with a short PDF.  
- [ ] Add `POST /pages/{pageId}/retry`.  
- [ ] Add minimal error handling and status checks.  

**Copilot prompts**:
- “Create a FastAPI `POST /documents` endpoint that accepts a PDF (`UploadFile`), saves it under `/data/pdfs`, inserts a row into `documents` (psycopg), and enqueues an RQ job `process_document(doc_id)`.”
- “Write a PyMuPDF function that renders each page of a PDF to PNG at ~150–200 DPI and returns a list of file paths.”
- “Create a Pydantic model that enforces exactly 10 questions labeled 1..10, each with four options A–D and exactly one correct.”
- “Implement `process_single_page(page_id)` that loads image bytes, calls Gemini with a strict prompt, validates response with Pydantic, and writes normalized rows into `questions` and `question_options` using psycopg.”

---

## 14) Testing & Debugging

- Use Swagger at `/docs` to upload PDFs and inspect responses.
- Check the worker logs (RQ) for LLM errors/JSON parse issues.
- Inspect `llm_audit` table for raw payloads.
- Confirm rendered images exist in `/data/pages/{docId}/`.

---

## 15) Switching to OpenAI (later)

- Replace only `llm.py`:
  - Call OpenAI **vision**/multimodal (GPT-5) with the same **prompt** + image bytes.
  - Keep output exactly the same JSON; reuse `PageQuizPayload` validation.
- Keep everything else identical.

---

## 16) Next Iterations (optional)

- Parallelize per-page jobs (enqueue each page) + concurrency controls.
- Add tiny HTML admin page (upload + status table + retry buttons).
- Add difficulty-balance validation in worker.
- Add CSV/JSON export endpoints.
- Add auth (e.g., HTTP Basic for admin) when you’re ready.

---

## 17) Risks & Mitigations

- **LLM JSON drift** → strict prompt + Pydantic; if invalid, mark `failed` and retry.
- **OCR edge cases** (low-quality scans) → consider OCR text assist later.
- **Token/cost spikes** → limit concurrency and page count, cache failures, manual retry.
- **Large PDFs** → stream uploads; page-by-page enqueueing to avoid long locks.

---

## 18) Useful psql snippets

```sql
-- recent documents
SELECT id, title, status, total_pages, created_at FROM documents ORDER BY created_at DESC LIMIT 20;

-- failed pages for a doc
SELECT page_index, error FROM document_pages WHERE document_id = $1 AND status='failed';

-- count questions per difficulty for a doc
SELECT q.difficulty, COUNT(*) 
FROM questions q
JOIN document_pages p ON p.id = q.document_page_id
WHERE p.document_id = $1
GROUP BY q.difficulty;
```

---

## 19) Final Checklist

- [ ] Docker Compose runs (postgres, redis, backend, worker)
- [ ] Migration executed
- [ ] `/documents` upload works
- [ ] Images generated in `/data/pages/{docId}/`
- [ ] LLM returns strict JSON (validated)
- [ ] Questions persisted
- [ ] You can retry failed pages
- [ ] Documentation (this file) stored in repo root

---

**You’re good to build.** If you want, I can also drop a minimal HTML admin page and a Postman collection next.