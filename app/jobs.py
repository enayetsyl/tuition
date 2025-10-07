from rq import Queue
from redis import Redis
from .config import settings
from .repo import set_document_status, upsert_pages, set_page_status, insert_questions, insert_llm_audit, get_document
from .storage import pdf_path
from .pdf_utils import pdf_to_images
from .llm import call_gemini
from .llm_schema import PageQuizPayload

import orjson

redis = Redis.from_url(settings.redis_url)
q = Queue("process", connection=redis)


def enqueue_process_document(doc_id: str):
    return q.enqueue(process_document, doc_id)


def process_document(doc_id: str):
    set_document_status(doc_id, "processing")
    # Render pages
    doc = get_document(doc_id)
    if not doc or not doc.get("source_pdf_path"):
        raise RuntimeError("Source PDF path not found in DB")
    doc_pdf_path = doc["source_pdf_path"]

    page_paths = pdf_to_images(doc_id, doc_pdf_path)
    upsert_pages(doc_id, page_paths)

    # Sequentially process pages for MVP
    from .repo import get_pages_for_document
    pages = get_pages_for_document(doc_id)
    total = len(pages)
    for p in pages:
        process_single_page(p["id"])  # id is text

    set_document_status(doc_id, "completed", total_pages=total)


def process_single_page(page_id: str):
    set_page_status(page_id, "processing")
    from .repo import get_page
    page = get_page(page_id)
    if not page:
        set_page_status(page_id, "failed", error="Page not found")
        return
    # Load image bytes
    from pathlib import Path
    img_path = Path(page["image_path"])  # type: ignore
    img_bytes = img_path.read_bytes()

    # Call LLM
    request_payload = {"pageId": page_id}
    try:
        resp = call_gemini(page_id, img_bytes)
        insert_llm_audit(page_id, request_payload, resp, "sent")
        # Validate
        payload = PageQuizPayload.model_validate(resp)
        insert_questions(page_id, orjson.loads(payload.model_dump_json()))
        set_page_status(page_id, "completed", llm_model=settings.gemini_model)
    except Exception as e:
        insert_llm_audit(page_id, request_payload, None, "failed")
        set_page_status(page_id, "failed", error=str(e))
