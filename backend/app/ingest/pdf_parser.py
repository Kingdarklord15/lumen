"""Page-preserving PDF text extraction. PyMuPDF when installed, pypdfium2 otherwise."""
from __future__ import annotations

from pathlib import Path


class ParseError(RuntimeError):
    pass


def extract_pages(pdf_path: Path) -> list[tuple[int, str]]:
    """Returns [(page_number starting at 1, text)]."""
    try:
        import fitz  # type: ignore  # PyMuPDF

        try:
            doc = fitz.open(pdf_path)
        except Exception as e:
            raise ParseError(str(e)) from e
        with doc:
            return [(i + 1, page.get_text("text") or "") for i, page in enumerate(doc)]
    except ImportError:
        pass
    try:
        import pypdfium2 as pdfium  # type: ignore
    except ImportError as e:
        raise ParseError("install pymupdf (pip install pymupdf) to parse PDFs") from e
    try:
        pdf = pdfium.PdfDocument(str(pdf_path))
    except Exception as e:
        raise ParseError(str(e)) from e
    pages = []
    for i in range(len(pdf)):
        tp = pdf[i].get_textpage()
        pages.append((i + 1, tp.get_text_range() or ""))
    pdf.close()
    return pages


def page_count(pdf_path: Path) -> int:
    return len(extract_pages(pdf_path))
