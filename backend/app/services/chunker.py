"""Sentence-aware chunking that preserves page numbers and section headings."""
from dataclasses import dataclass

from app.config import settings
from app.utils.text import analyze_text


@dataclass
class Chunk:
    chunk_index: int
    page_number: int
    section: str | None
    text: str


def chunk_pages(pages: list[tuple[int, str]], size: int | None = None, overlap: int | None = None) -> list[Chunk]:
    """pages: [(page_number, text)] -> chunks of ~size chars with sentence-boundary overlap."""
    size = size or settings.chunk_size_chars
    overlap = overlap if overlap is not None else settings.chunk_overlap_chars
    chunks: list[Chunk] = []
    section: str | None = None
    for page_number, text in pages:
        sentences = analyze_text(text)
        buf: list[str] = []
        buf_len = 0
        buf_section = section
        has_body = False

        def flush(carry_overlap: bool = True):
            nonlocal buf, buf_len, buf_section, has_body
            body = "\n".join(buf).strip()
            if body:
                chunks.append(Chunk(len(chunks), page_number, buf_section, body))
            keep: list[str] = []
            kept = 0
            for s_ in reversed(buf if carry_overlap else []):
                if kept + len(s_) > overlap:
                    break
                keep.insert(0, s_)
                kept += len(s_) + 1
            buf, buf_len = keep, kept
            buf_section = section
            has_body = bool(keep)

        for sent, heading in sentences:
            if heading:
                if buf and has_body:
                    flush(carry_overlap=False)  # sections start new chunks; never overlap across them
                has_body = False
                section = sent[:200]
                buf_section = section
            else:
                has_body = True
            pieces = [sent[i : i + size] for i in range(0, len(sent), size)] if len(sent) > size * 1.5 else [sent]
            for piece in pieces:
                if buf_len + len(piece) > size and buf:
                    flush()
                buf.append(piece)
                buf_len += len(piece) + 1
        if buf:
            body = "\n".join(buf).strip()
            if body and not (chunks and chunks[-1].text.endswith(body) and chunks[-1].page_number == page_number):
                chunks.append(Chunk(len(chunks), page_number, buf_section, body))
    for i, c in enumerate(chunks):
        c.chunk_index = i
    return chunks
