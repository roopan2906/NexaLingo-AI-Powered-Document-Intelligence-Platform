"""OCR for scanned PDFs and images.

Engine order:
1. Tesseract via pytesseract (requires the ``tesseract`` binary; multilingual if language packs exist).
2. RapidOCR (ONNX, models bundled in the pip wheel) when Tesseract is not installed.
If neither is available an ``OCRUnavailableError`` with install instructions is raised.
"""
import logging
import shutil
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageFilter, ImageOps

logger = logging.getLogger("nexalingo.ocr")

TESSERACT_LANGS = {"eng": "en", "tam": "ta", "hin": "hi", "fra": "fr", "deu": "de", "jpn": "jpn"}
INSTALL_HINT = (
    "OCR is unavailable. Install the Tesseract OCR engine (e.g. `apt install tesseract-ocr` or "
    "`brew install tesseract`) or `pip install rapidocr-onnxruntime`."
)


class OCRUnavailableError(RuntimeError):
    pass


@dataclass
class OCRResult:
    text: str
    confidence: float | None
    engine: str


def preprocess(img: Image.Image) -> Image.Image:
    """Grayscale, upscale small images, normalise contrast and lightly sharpen."""
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("L", "RGB"):
        img = img.convert("RGB")
    gray = ImageOps.grayscale(img)
    longest = max(gray.size)
    if longest < 1500:
        scale = min(3.0, 1500 / max(longest, 1))
        gray = gray.resize((int(gray.width * scale), int(gray.height * scale)), Image.LANCZOS)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    return gray.filter(ImageFilter.SHARPEN)


@lru_cache(maxsize=1)
def _tesseract_info() -> tuple[bool, str]:
    if not shutil.which("tesseract"):
        return False, ""
    try:
        import pytesseract

        langs = [code for code in pytesseract.get_languages(config="") if code in TESSERACT_LANGS]
        return True, "+".join(sorted(langs, key=lambda c: c != "eng")) or "eng"
    except Exception:  # noqa: BLE001
        return False, ""


@lru_cache(maxsize=1)
def _rapid():
    try:
        from rapidocr_onnxruntime import RapidOCR

        return RapidOCR()
    except Exception as exc:  # noqa: BLE001
        logger.info("RapidOCR unavailable: %s", exc)
        return None


def available_engine() -> str | None:
    if _tesseract_info()[0]:
        return "tesseract"
    if _rapid() is not None:
        return "rapidocr"
    return None


def ocr_image(img: Image.Image) -> OCRResult:
    ok, langs = _tesseract_info()
    if ok:
        import pytesseract

        prepared = preprocess(img)
        data = pytesseract.image_to_data(prepared, lang=langs, output_type=pytesseract.Output.DICT)
        confs = [float(c) for c, t in zip(data["conf"], data["text"]) if str(t).strip() and float(c) >= 0]
        text = pytesseract.image_to_string(prepared, lang=langs)
        return OCRResult(text.strip(), round(sum(confs) / len(confs) / 100, 3) if confs else None, f"tesseract[{langs}]")
    engine = _rapid()
    if engine is not None:
        import numpy as np

        arr = np.array(preprocess(img).convert("RGB"))
        result, _ = engine(arr)
        if not result:
            return OCRResult("", None, "rapidocr")
        lines = _group_lines(result)
        confs = [float(r[2]) for r in result]
        return OCRResult("\n".join(lines), round(sum(confs) / len(confs), 3), "rapidocr")
    raise OCRUnavailableError(INSTALL_HINT)


def _group_lines(result) -> list[str]:
    """Group RapidOCR boxes into reading-order text lines."""
    items = []
    for box, text, _ in result:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        items.append((sum(ys) / 4, min(xs), max(ys) - min(ys), text))
    items.sort(key=lambda t: t[0])
    lines: list[list[tuple]] = []
    for it in items:
        if lines and abs(lines[-1][-1][0] - it[0]) < max(it[2], 8) * 0.6:
            lines[-1].append(it)
        else:
            lines.append([it])
    return [" ".join(t[3] for t in sorted(line, key=lambda t: t[1])) for line in lines]
