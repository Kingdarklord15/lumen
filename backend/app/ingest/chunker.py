"""Split page texts into overlapping chunks that never cross a page boundary,
tagged with the section they fall in. The reference list is dropped."""
from __future__ import annotations

import re
from dataclasses import dataclass

SECTION_RE = re.compile(
    r"^\s*(?:\d{1,2}(?:\.\d{1,2})*\.?\s+)?(abstract|introduction|background|related work|materials and methods|methods?|"
    r"methodology|experimental(?: section| details| procedures?)?|results(?: and discussion)?|discussion|conclusions?|"
    r"summary|acknowledg(?:e)?ments?|references|bibliography|supplementary(?: information| material)?)\s*:?\s*$",
    re.I,
)
STOP_SECTIONS = {"references", "bibliography", "acknowledgments", "acknowledgements", "acknowledgment", "acknowledgement"}


@dataclass
class Chunk:
    seq: int
    page: int
    section: str
    text: str


def _clean(text: str) -> str:
    text = text.replace("­", "")
    text = re.sub(r"-\n(?=[a-z])", "", text)          # de-hyphenate line breaks
    text = re.sub(r"[ \t]+", " ", text)
    return text


def chunk_pages(pages: list[tuple[int, str]], size: int = 1000, overlap: int = 150) -> list[Chunk]:
    chunks: list[Chunk] = []
    section = "body"
    stopped = False
    for page_no, raw in pages:
        if stopped:
            break
        buf: list[str] = []
        buf_section = section

        def flush():
            nonlocal buf
            text = " ".join(" ".join(buf).split())
            if len(text) < 40:
                buf = []
                return
            start = 0
            while start < len(text):
                end = min(len(text), start + size)
                if end < len(text):
                    cut = text.rfind(". ", start + size // 2, end)
                    if cut != -1:
                        end = cut + 1
                piece = text[start:end].strip()
                if len(piece) >= 40:
                    chunks.append(Chunk(len(chunks), page_no, buf_section, piece))
                if end >= len(text):
                    break
                start = max(end - overlap, start + 1)
            buf = []

        for line in _clean(raw).splitlines():
            m = SECTION_RE.match(line)
            if m:
                flush()
                name = m.group(1).lower()
                if name in STOP_SECTIONS:
                    stopped = True
                    break
                section = buf_section = name
                continue
            if line.strip():
                buf.append(line.strip())
        if not stopped:
            flush()
    return chunks
