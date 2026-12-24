"""Text extraction for PDF, DOCX, TXT and images, with automatic OCR routing.

Every extractor returns page-level text so page numbers and source locations are preserved.
"""
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from app.services import ocr_service
from app.services.ocr_service import OCRUnavailableError
from app.utils.files import IMAGE_TYPES

logger = logging.getLogger("nexalingo.extract")

MIN_TEXT_CHARS_PER_PAGE = 25  # below this a PDF page is treated as scanned
VIRTUAL_PAGE_CHARS = 3000


class ExtractionError(RuntimeError):
    pass


class ProcessingTimeout(ExtractionError):
    pass


@dataclass
class PageText:
    page_number: int
    text: str
    method: str = "text"  # text | ocr
    ocr_confidence: float | None = None
    estimated: bool = False


@dataclass
class ExtractionResult:
    pages: list[PageText]
    metadata: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def ocr_used(self) -> bool:
        return any(p.method == "ocr" for p in self.pages)

    @property
    def full_text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text)


def _check_deadline(deadline: float | None) -> None:
    if deadline and time.monotonic() > deadline:
        raise ProcessingTimeout("Processing exceeded the configured time limit.")


def extract_document(path: Path, file_type: str, deadline: float | None = None) -> ExtractionResult:
    file_type = file_type.lower()
    if file_type == "pdf":
        return extract_pdf(path, deadline)
    if file_type == "docx":
        return extract_docx(path)
    if file_type == "txt":
        return extract_txt(path)
    if file_type in IMAGE_TYPES:
        return extract_image(path)
    raise ExtractionError(f"Unsupported file type: {file_type}")


# ------------------------------------------------------------------ PDF
def extract_pdf(path: Path, deadline: float | None = None) -> ExtractionResult:
    import pymupdf

    try:
        doc = pymupdf.open(path)
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError("The PDF could not be opened. It may be corrupted or encrypted.") from exc
    with doc:
        if doc.needs_pass:
            raise ExtractionError("The PDF is password-protected and cannot be processed.")
        meta = {k: v for k, v in (doc.metadata or {}).items() if v}
        pages: list[PageText] = []
        warnings: list[str] = []
        ocr_blocked = False
        for i, page in enumerate(doc, start=1):
            _check_deadline(deadline)
            text = page.get_text("text") or ""
            if len(text.strip()) >= MIN_TEXT_CHARS_PER_PAGE:
                pages.append(PageText(i, _normalize(text)))
                continue
            # Scanned / image-only page -> OCR
            if ocr_blocked:
                pages.append(PageText(i, _normalize(text)))
                continue
            try:
                pix = page.get_pixmap(dpi=200)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                res = ocr_service.ocr_image(img)
                pages.append(PageText(i, _normalize(res.text), "ocr", res.confidence))
                meta["ocr_engine"] = res.engine
            except OCRUnavailableError as exc:
                ocr_blocked = True
                warnings.append(f"Page {i} appears to be scanned but OCR is unavailable. {exc}")
                pages.append(PageText(i, _normalize(text)))
        meta["pdf_page_count"] = len(doc)
    return ExtractionResult(pages, meta, warnings)


# ------------------------------------------------------------------ DOCX
def extract_docx(path: Path) -> ExtractionResult:
    import docx

    try:
        d = docx.Document(str(path))
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError("The DOCX file could not be read.") from exc
    lines: list[str] = []
    explicit_breaks: list[int] = []  # line indexes where a hard page break occurs
    for para in d.paragraphs:
        if 'w:br w:type="page"' in para._p.xml or "w:lastRenderedPageBreak" in para._p.xml:
            explicit_breaks.append(len(lines))
        if para.text.strip():
            lines.append(para.text.strip())
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                lines.append(" | ".join(cells))
    cp = d.core_properties
    meta = {k: str(v) for k, v in {"title": cp.title, "author": cp.author, "subject": cp.subject, "created": cp.created, "last_modified_by": cp.last_modified_by}.items() if v}
    if explicit_breaks:
        pages, start = [], 0
        for b in sorted(set(explicit_breaks)) + [len(lines)]:
            chunk = lines[start:b]
            if chunk:
                pages.append(PageText(len(pages) + 1, "\n".join(chunk)))
            start = max(start, b)
        meta["pagination"] = "native"
        return ExtractionResult(pages, meta)
    meta["pagination"] = "estimated"
    return ExtractionResult(_virtual_pages("\n".join(lines)), meta)


# ------------------------------------------------------------------ TXT
def extract_txt(path: Path) -> ExtractionResult:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    else:  # pragma: no cover
        raise ExtractionError("The text file encoding could not be determined.")
    meta = {"encoding": enc, "pagination": "estimated"}
    if "\f" in text:
        parts = [p for p in text.split("\f") if p.strip()]
        meta["pagination"] = "native"
        return ExtractionResult([PageText(i, _normalize(p)) for i, p in enumerate(parts, 1)], meta)
    return ExtractionResult(_virtual_pages(_normalize(text)), meta)


# ------------------------------------------------------------------ Images
def extract_image(path: Path) -> ExtractionResult:
    try:
        img = Image.open(path)
        img.load()
    except Exception as exc:  # noqa: BLE001
        raise ExtractionError("The image could not be opened.") from exc
    meta = {"width": img.width, "height": img.height, "image_format": img.format}
    try:
        res = ocr_service.ocr_image(img)
    except OCRUnavailableError as exc:
        raise ExtractionError(str(exc)) from exc
    meta["ocr_engine"] = res.engine
    warnings = [] if res.text.strip() else ["No text could be recognised in this image."]
    return ExtractionResult([PageText(1, _normalize(res.text), "ocr", res.confidence)], meta, warnings)


# ------------------------------------------------------------------ helpers
def _normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00ad", "")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # de-hyphenate wrapped words
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _virtual_pages(text: str) -> list[PageText]:
    """Split page-less formats into ~3000 character pages on paragraph boundaries (flagged as estimated)."""
    paras = [p for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    pages: list[PageText] = []
    buf: list[str] = []
    size = 0
    for p in paras:
        if size + len(p) > VIRTUAL_PAGE_CHARS and buf:
            pages.append(PageText(len(pages) + 1, "\n".join(buf), estimated=True))
            buf, size = [], 0
        buf.append(p)
        size += len(p) + 1
    if buf:
        pages.append(PageText(len(pages) + 1, "\n".join(buf), estimated=True))
    return pages or [PageText(1, "", estimated=True)]
