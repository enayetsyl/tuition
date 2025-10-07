from typing import List
import fitz  # PyMuPDF
from .storage import page_image_path


def pdf_to_images(doc_id: str, source_pdf_path: str, dpi: int = 180) -> List[str]:
    """Render each page to PNG and return file paths."""
    paths: List[str] = []
    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)
    with fitz.open(source_pdf_path) as pdf:
        for i, page in enumerate(pdf):
            pix = page.get_pixmap(matrix=mat, alpha=False)
            out_path = page_image_path(doc_id, i)
            pix.save(out_path.as_posix())
            paths.append(out_path.as_posix())
    return paths
