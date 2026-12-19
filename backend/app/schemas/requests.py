"""Request bodies for the AI feature endpoints."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator

SummaryType = Literal["short", "detailed", "executive", "bullets", "chapter_wise", "key_findings"]
Length = Literal["short", "medium", "long"]
LangCode = Literal["en", "ta", "hi", "fr", "de", "ja"]


class SummarizeRequest(BaseModel):
    document_id: int
    summary_type: SummaryType = "short"
    length: Length = "medium"
    language: LangCode | None = None


class ChatAskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    document_ids: list[int] = Field(min_length=1, max_length=10)
    session_id: int | None = None


class EntityRequest(BaseModel):
    document_id: int
    refresh: bool = False
    categories: list[str] | None = None


class DocumentIdRequest(BaseModel):
    document_id: int


class KeywordRequest(BaseModel):
    document_id: int
    top_n: int = Field(default=20, ge=5, le=50)


class ClassifyRequest(BaseModel):
    document_id: int
    refresh: bool = False


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    mode: Literal["semantic", "keyword"] = "semantic"
    top_k: int = Field(default=10, ge=1, le=50)
    document_ids: list[int] | None = None
    document_name: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=50)
    file_type: str | None = Field(default=None, max_length=10)
    uploaded_after: date | None = None
    uploaded_before: date | None = None


class CompareRequest(BaseModel):
    document_a_id: int
    document_b_id: int

    @field_validator("document_b_id")
    @classmethod
    def _different(cls, v, info):
        if info.data.get("document_a_id") == v:
            raise ValueError("Choose two different documents to compare.")
        return v


class TranslateRequest(BaseModel):
    text: str | None = Field(default=None, max_length=100_000)
    document_id: int | None = None
    source_language: LangCode | None = None
    target_language: LangCode

    @field_validator("document_id")
    @classmethod
    def _one_of(cls, v, info):
        if v is None and not info.data.get("text"):
            raise ValueError("Provide either 'text' or 'document_id'.")
        return v


class ReportRequest(BaseModel):
    document_id: int
    format: Literal["pdf", "docx", "txt", "json", "csv"] = "pdf"
    title: str | None = Field(default=None, max_length=200)
