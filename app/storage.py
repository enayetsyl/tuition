from pathlib import Path
from .config import settings

PDF_DIR = Path(settings.pdf_dir)
PAGE_DIR = Path(settings.page_dir)

PDF_DIR.mkdir(parents=True, exist_ok=True)
PAGE_DIR.mkdir(parents=True, exist_ok=True)


def pdf_path(doc_id: str, filename: str) -> Path:
    return PDF_DIR / f"{doc_id}__{filename}"


def page_dir(doc_id: str) -> Path:
    p = PAGE_DIR / doc_id
    p.mkdir(parents=True, exist_ok=True)
    return p


def page_image_path(doc_id: str, index: int) -> Path:
    return page_dir(doc_id) / f"page_{index:04d}.png"
