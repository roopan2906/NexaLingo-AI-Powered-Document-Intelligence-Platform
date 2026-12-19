"""Upload validation and safe file naming."""
import hashlib
import re
import unicodedata
import uuid
import zipfile
from io import BytesIO
from pathlib import Path

from app.config import settings

MIME_BY_EXT = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
}
IMAGE_TYPES = {"png", "jpg", "jpeg"}


class FileValidationError(ValueError):
    pass


def sanitize_filename(name: str) -> str:
    """Return a display-safe base filename (no path components, control chars, or odd symbols)."""
    name = unicodedata.normalize("NFKC", name or "document").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    stem = re.sub(r"[^\w\s\-.()]", "_", stem, flags=re.UNICODE).strip(" .") or "document"
    ext = re.sub(r"[^A-Za-z0-9]", "", ext).lower()
    return f"{stem[:120]}.{ext}" if ext else stem[:120]


def file_extension(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def validate_content(ext: str, data: bytes) -> None:
    """Check that the bytes match the declared type (extension spoofing protection)."""
    if not data:
        raise FileValidationError("The file is empty.")
    if ext == "pdf":
        if not data.lstrip()[:5].startswith(b"%PDF-"):
            raise FileValidationError("The file is not a valid PDF.")
    elif ext == "png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise FileValidationError("The file is not a valid PNG image.")
    elif ext in ("jpg", "jpeg"):
        if not data.startswith(b"\xff\xd8\xff"):
            raise FileValidationError("The file is not a valid JPEG image.")
    elif ext == "docx":
        try:
            with zipfile.ZipFile(BytesIO(data)) as z:
                if "word/document.xml" not in z.namelist():
                    raise FileValidationError("The file is not a valid DOCX document.")
        except zipfile.BadZipFile as exc:
            raise FileValidationError("The file is not a valid DOCX document.") from exc
    elif ext == "txt":
        if b"\x00" in data[:4096]:
            raise FileValidationError("The file does not look like plain text.")


def new_stored_name(ext: str) -> str:
    return f"{uuid.uuid4().hex}.{ext}"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def user_upload_dir(user_id: int) -> Path:
    path = settings.upload_dir / str(user_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def safe_download_name(name: str) -> str:
    return re.sub(r'[^\w.\- ()]', "_", name)
