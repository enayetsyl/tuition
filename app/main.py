from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from typing import Optional
from uuid import UUID
from .config import settings
from .repo import insert_document, list_documents, get_document, get_pages_for_document, get_page, get_questions_with_options
from .storage import pdf_path
from .jobs import enqueue_process_document

app = FastAPI(title="Quiz Admin MVP")

# Serve simple static frontend at /ui
static_dir = (Path(__file__).parent / "static").resolve()
if static_dir.exists():
    app.mount("/ui", StaticFiles(directory=static_dir, html=True), name="ui")

@app.get("/")
def root():
    return {"ok": True}

@app.post("/documents")
async def create_document(file: UploadFile = File(...), title: Optional[str] = Form(None)):
    if file.content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(status_code=400, detail="Upload a PDF file")
    # Insert doc first to get id
    # For simplicity, insert with a temp path; we'll overwrite path after saving
    doc_id = insert_document(title, "")

    # Save pdf
    fname = file.filename or "upload.pdf"
    path = pdf_path(doc_id, fname)
    with open(path, "wb") as f:
        data = await file.read()
        f.write(data)

    # Update document row with correct path
    from .db import get_cursor
    with get_cursor() as cur:
        cur.execute("UPDATE documents SET source_pdf_path = %s WHERE id = %s", (path.as_posix(), UUID(doc_id)))

    job = enqueue_process_document(doc_id)
    return {"id": doc_id, "status": "queued", "job_id": str(job.id)}

@app.get("/documents")
def list_docs():
    return list_documents()

@app.get("/documents/{doc_id}")
def get_doc(doc_id: str):
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(404, "Not found")
    pages = get_pages_for_document(doc_id)
    return {"document": doc, "pages": pages}

@app.post("/documents/{doc_id}/ingest")
def reingest(doc_id: str):
    job = enqueue_process_document(doc_id)
    return {"id": doc_id, "status": "queued", "job_id": str(job.id)}

@app.get("/pages/{page_id}/image")
def get_page_image(page_id: str):
    page = get_page(page_id)
    if not page:
        raise HTTPException(404, "Not found")
    return FileResponse(page["image_path"], media_type="image/png")

@app.get("/pages/{page_id}/questions")
def get_page_questions(page_id: str):
    return get_questions_with_options(page_id)

@app.post("/pages/{page_id}/retry")
def retry_page(page_id: str):
    from .jobs import process_single_page
    process_single_page(page_id)
    return {"ok": True}
