from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    category: str
    confidence: float
    uncertain: bool
    candidates: list = []
    method: str = ""


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    filename: str
    file_type: str
    mime_type: str
    file_size: int
    page_count: int
    word_count: int
    language: str | None
    status: str
    error_message: str | None
    ocr_used: bool
    keywords: list[str] = []
    created_at: datetime
    processed_at: datetime | None
    category: CategoryOut | None = None


class DocumentDetail(DocumentOut):
    extraction_info: dict = {}
    summary_count: int = 0
    entity_count: int = 0
    chunk_count: int = 0


class UploadError(BaseModel):
    filename: str
    detail: str


class UploadResponse(BaseModel):
    documents: list[DocumentOut]
    errors: list[UploadError]


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int
    page: int
    page_size: int
