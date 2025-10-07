from typing import Any, Iterable
from uuid import UUID
from .db import get_cursor

# Documents

def insert_document(title: str | None, pdf_path: str) -> str:
    with get_cursor() as cur:
        cur.execute(
            """
            INSERT INTO documents (title, source_pdf_path)
            VALUES (%s, %s)
            RETURNING id::text
            """,
            (title, pdf_path),
        )
        return cur.fetchone()[0]


def set_document_status(doc_id: str, status: str, total_pages: int | None = None):
    with get_cursor() as cur:
        cur.execute(
            """
            UPDATE documents
               SET status = %s,
                   total_pages = COALESCE(%s, total_pages),
                   updated_at = now()
             WHERE id = %s
            """,
            (status, total_pages, UUID(doc_id)),
        )


def list_documents() -> list[dict[str, Any]]:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id::text AS id, title, status, total_pages, created_at, updated_at
            FROM documents
            ORDER BY created_at DESC
            LIMIT 100
            """
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def get_document(doc_id: str) -> dict | None:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id::text AS id, title, source_pdf_path, status, total_pages, created_at, updated_at
            FROM documents WHERE id = %s
            """,
            (UUID(doc_id),),
        )
        row = cur.fetchone()
        if not row:
            return None
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))

# Pages

def upsert_pages(doc_id: str, page_paths: list[str]):
    with get_cursor() as cur:
        for idx, path in enumerate(page_paths):
            cur.execute(
                """
                INSERT INTO document_pages (document_id, page_index, image_path)
                VALUES (%s, %s, %s)
                ON CONFLICT (document_id, page_index)
                DO UPDATE SET image_path = EXCLUDED.image_path,
                              updated_at = now()
                RETURNING id::text
                """,
                (UUID(doc_id), idx, path),
            )


def get_pages_for_document(doc_id: str) -> list[dict[str, Any]]:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id::text AS id, page_index, image_path, status, error, llm_model, token_usage, created_at, updated_at
            FROM document_pages WHERE document_id = %s
            ORDER BY page_index ASC
            """,
            (UUID(doc_id),),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def get_page(page_id: str) -> dict | None:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT id::text AS id, document_id::text AS document_id, page_index, image_path, status, error
            FROM document_pages WHERE id = %s
            """,
            (UUID(page_id),),
        )
        row = cur.fetchone()
        if not row:
            return None
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))


def set_page_status(page_id: str, status: str, error: str | None = None, llm_model: str | None = None, token_usage: dict | None = None):
    with get_cursor() as cur:
        cur.execute(
            """
            UPDATE document_pages
               SET status = %s,
                   error = %s,
                   llm_model = COALESCE(%s, llm_model),
                   token_usage = COALESCE(%s::jsonb, token_usage),
                   updated_at = now()
             WHERE id = %s
            """,
            (status, error, llm_model, (token_usage and json.dumps(token_usage)) or None, UUID(page_id)),
        )

# Questions
import json

def insert_questions(page_id: str, payload: dict):
    with get_cursor() as cur:
        for q in payload["questions"]:
            cur.execute(
                """
                INSERT INTO questions (document_page_id, number_on_page, prompt, difficulty, explanation)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id::text
                """,
                (UUID(page_id), q["numberOnPage"], q["prompt"], q["difficulty"], q.get("explanation")),
            )
            qid = cur.fetchone()[0]
            for opt in q["options"]:
                cur.execute(
                    """
                    INSERT INTO question_options (question_id, label, text, is_correct)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (UUID(qid), opt["label"], opt["text"], bool(opt["isCorrect"]))
                )

# Audit

def insert_llm_audit(page_id: str, request_payload: dict, response_payload: dict | None, status: str):
    with get_cursor() as cur:
        cur.execute(
            """
            INSERT INTO llm_audit (document_page_id, request_payload, response_payload, status)
            VALUES (%s, %s, %s, %s)
            """,
            (UUID(page_id), json.dumps(request_payload), json.dumps(response_payload) if response_payload else None, status)
        )


def get_questions_with_options(page_id: str) -> list[dict]:
    with get_cursor() as cur:
        cur.execute(
            """
            SELECT q.id::text, q.document_page_id::text, q.number_on_page, q.prompt, q.difficulty::text, q.explanation
            FROM questions q WHERE q.document_page_id = %s ORDER BY q.number_on_page
            """,
            (UUID(page_id),),
        )
        q_rows = cur.fetchall()
        result = []
        for row in q_rows:
            q_id = row[0]
            cur.execute(
                """
                SELECT label, text, is_correct FROM question_options WHERE question_id = %s ORDER BY label
                """,
                (UUID(q_id),),
            )
            opts = [
                {"label": o[0], "text": o[1], "is_correct": o[2]}
                for o in cur.fetchall()
            ]
            result.append({
                "question": {
                    "id": row[0],
                    "document_page_id": row[1],
                    "number_on_page": row[2],
                    "prompt": row[3],
                    "difficulty": row[4],
                    "explanation": row[5],
                },
                "options": opts,
            })
        return result
