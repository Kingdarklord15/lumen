"""Figure extraction: images + their captions + page numbers."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

CAPTION_RE = re.compile(r"^\s*(fig(?:ure)?\.?\s*(\d+[a-z]?))[.:|\s-]", re.I)
MIN_SIDE = 120


@dataclass
class ExtractedFigure:
    page: int
    label: str
    caption: str
    image_path: Path


def _captions_from_text(text: str) -> list[tuple[str, str]]:
    """[(label, caption)] — caption runs until a blank line or 600 chars."""
    out = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = CAPTION_RE.match(line)
        if not m:
            continue
        cap = [line.strip()]
        for nxt in lines[i + 1:i + 8]:
            if not nxt.strip() or CAPTION_RE.match(nxt):
                break
            cap.append(nxt.strip())
        out.append((f"Figure {m.group(2)}", " ".join(cap)[:600]))
    return out


def extract_figures(pdf_path: Path, out_dir: Path, pub_id: str) -> list[ExtractedFigure]:
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        import pymupdf  # type: ignore
    except ImportError:
        return _extract_with_pdfium(pdf_path, out_dir, pub_id)
    figs: list[ExtractedFigure] = []
    with pymupdf.open(pdf_path) as doc:
        for pno, page in enumerate(doc, start=1):
            blocks = page.get_text("blocks")
            caption_blocks = [(b[1], b[4]) for b in blocks if CAPTION_RE.match(b[4] or "")]
            for n, info in enumerate(page.get_image_info(xrefs=True)):
                x0, y0, x1, y1 = info["bbox"]
                if (x1 - x0) < MIN_SIDE or (y1 - y0) < MIN_SIDE:
                    continue
                # caption = the first caption block below the image (or the nearest one)
                below = sorted((cy - y1, txt) for cy, txt in caption_blocks if cy >= y1 - 5)
                near = below[0][1] if below else (caption_blocks[0][1] if caption_blocks else "")
                m = CAPTION_RE.match(near or "")
                label = f"Figure {m.group(2)}" if m else f"p{pno}-img{n + 1}"
                path = out_dir / f"{pub_id}_p{pno}_{n + 1}.png"
                try:
                    pix = page.get_pixmap(clip=pymupdf.Rect(x0, y0, x1, y1), dpi=144)
                    pix.save(path)
                except Exception:
                    continue
                figs.append(ExtractedFigure(pno, label, " ".join((near or "").split())[:600], path))
    return figs


def _extract_with_pdfium(pdf_path: Path, out_dir: Path, pub_id: str) -> list[ExtractedFigure]:
    """Fallback: render each page that has a figure caption, at reduced size."""
    try:
        import pypdfium2 as pdfium  # type: ignore
    except ImportError:
        return []
    figs: list[ExtractedFigure] = []
    pdf = pdfium.PdfDocument(str(pdf_path))
    for i in range(len(pdf)):
        page = pdf[i]
        caps = _captions_from_text(page.get_textpage().get_text_range() or "")
        if not caps:
            continue
        path = out_dir / f"{pub_id}_p{i + 1}.png"
        try:
            page.render(scale=1.2).to_pil().save(path)
        except Exception:
            continue
        for label, cap in caps:
            figs.append(ExtractedFigure(i + 1, label, cap, path))
    pdf.close()
    return figs
