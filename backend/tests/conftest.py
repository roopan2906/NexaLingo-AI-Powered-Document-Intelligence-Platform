"""Test configuration: isolated temp database/storage and the lightweight AI engines (no downloads)."""
import io
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="nexalingo-tests-"))
os.environ.update(
    DATABASE_URL=f"sqlite:///{_TMP / 'test.db'}",
    UPLOAD_DIR=str(_TMP / "uploads"),
    VECTOR_DIR=str(_TMP / "vectors"),
    REPORT_DIR=str(_TMP / "reports"),
    SECRET_KEY="test-secret-key-for-pytest-only-0123456789",
    AI_MODE="lightweight",
    RATE_LIMIT_ENABLED="false",
    ENVIRONMENT="test",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app import models  # noqa: E402,F401


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    for d in ("uploads", "vectors", "reports"):
        shutil.rmtree(_TMP / d, ignore_errors=True)
    yield


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _register(client, email="alice@example.com", name="Alice", password="Passw0rdX"):
    r = client.post("/api/auth/register", json={"email": email, "full_name": name, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def auth(client):
    return _register(client)


@pytest.fixture()
def auth_bob(client):
    return _register(client, "bob@example.com", "Bob")


@pytest.fixture()
def register_user(client):
    return lambda email, name="User": _register(client, email, name)


# ----------------------------------------------------------------------- sample documents
REPORT_TEXT = """Project Phoenix Status Report

Introduction
Project Phoenix is a document intelligence initiative led by Acme Technologies Inc. The objective of the project is to automate the review of contracts and invoices using natural language processing.
The programme started in Chennai on 12 March 2026 with a budget of $250,000.

Methodology
The team used optical character recognition and transformer models to extract text. Retrieval augmented generation was applied so that every answer is grounded in the source documents.

Results
We found that automated review reduced processing time by 45%. Accuracy improved significantly after the second iteration. Total costs were $120,000 for development and $80,000 for infrastructure.

Action Items
Priya Kumar will submit the final project report by 25 December 2026.
Ravi Shankar must review the security audit before 15 January 2027.

Conclusion
We recommend extending the pilot to all regional offices. Contact the programme office at phoenix@acme.example or +91 98765 43210 for details.
"""

REPORT_TEXT_V2 = REPORT_TEXT.replace("$250,000", "$300,000").replace("45%", "52%").replace("Chennai", "Mumbai") + "\nRisks\nVendor delays may affect the schedule.\n"

INVOICE_TEXT = """INVOICE
Invoice No: INV-2026-0042
Bill to: Globex Corporation, 100 Main Street
Invoice date: 5 January 2026   Due date: 4 February 2026
Description Quantity Unit price
Consulting services 10 $150.00
Subtotal $1,500.00
Tax 18% $270.00
Total due $1,770.00
Payment terms: net 30 days. Please pay the amount due by bank transfer.
"""


def make_pdf(pages: list[str]) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(40, 40, 555, 800), text, fontsize=10)
    out = doc.tobytes()
    doc.close()
    return out


def make_text_image(lines: list[str], size=(1100, 400)) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(img)
    f = ImageFont.load_default(size=38)
    for i, line in enumerate(lines):
        d.text((30, 30 + i * 70), line, fill="black", font=f)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_scanned_pdf(lines: list[str]) -> bytes:
    import pymupdf

    png = make_text_image(lines)
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=300)
    page.insert_image(page.rect, stream=png)
    out = doc.tobytes()
    doc.close()
    return out


def make_docx(text: str) -> bytes:
    import docx

    d = docx.Document()
    d.core_properties.author = "Test Author"
    for para in text.split("\n"):
        d.add_paragraph(para)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


@pytest.fixture()
def upload(client):
    def _upload(headers, name, data, content_type="application/octet-stream"):
        r = client.post("/api/documents/upload", headers=headers, files=[("files", (name, data, content_type))])
        assert r.status_code == 201, r.text
        body = r.json()
        return body

    return _upload


@pytest.fixture()
def processed_doc(client, upload):
    """Upload a text report and return a function giving the processed document dict."""

    def _make(headers, text=REPORT_TEXT, name="phoenix.txt"):
        body = upload(headers, name, text.encode())
        assert not body["errors"], body["errors"]
        doc_id = body["documents"][0]["id"]
        d = client.get(f"/api/documents/{doc_id}", headers=headers).json()
        assert d["status"] == "processed", d
        return d

    return _make
