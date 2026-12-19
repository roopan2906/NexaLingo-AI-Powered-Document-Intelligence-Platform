from pathlib import Path

from tests.conftest import INVOICE_TEXT, REPORT_TEXT, make_docx, make_pdf, make_scanned_pdf, make_text_image


def test_upload_txt_processes_and_extracts_metadata(client, auth, upload):
    body = upload(auth, "report.txt", REPORT_TEXT.encode())
    doc = body["documents"][0]
    assert doc["filename"] == "report.txt" and doc["file_type"] == "txt" and doc["file_size"] == len(REPORT_TEXT.encode())
    d = client.get(f"/api/documents/{doc['id']}", headers=auth).json()
    assert d["status"] == "processed"
    assert d["word_count"] > 100 and d["page_count"] >= 1 and d["language"] == "en"
    assert d["chunk_count"] > 0 and d["entity_count"] > 0
    assert d["keywords"]
    assert d["category"] is not None


def test_pdf_extraction_keeps_pages(client, auth, upload):
    pdf = make_pdf(["First page about apples and orchards in Spain. " * 3, "Second page about oranges and citrus farming. " * 3])
    doc = upload(auth, "fruit.pdf", pdf)["documents"][0]
    d = client.get(f"/api/documents/{doc['id']}", headers=auth).json()
    assert d["status"] == "processed" and d["page_count"] == 2 and d["ocr_used"] is False
    pages = client.get(f"/api/documents/{doc['id']}/text", headers=auth).json()["pages"]
    assert [p["page_number"] for p in pages] == [1, 2]
    assert "apples" in pages[0]["text"] and "oranges" in pages[1]["text"]
    assert all(p["method"] == "text" for p in pages)


def test_docx_extraction(client, auth, upload):
    doc = upload(auth, "memo.docx", make_docx(REPORT_TEXT))["documents"][0]
    d = client.get(f"/api/documents/{doc['id']}", headers=auth).json()
    assert d["status"] == "processed"
    assert d["extraction_info"]["author"] == "Test Author"
    text = client.get(f"/api/documents/{doc['id']}/text", headers=auth).json()["pages"][0]["text"]
    assert "Project Phoenix" in text


def test_image_ocr(client, auth, upload):
    png = make_text_image(["Invoice 4821 total due 1,250.00 USD", "Please pay before 25 December 2026"])
    doc = upload(auth, "scan.png", png)["documents"][0]
    d = client.get(f"/api/documents/{doc['id']}", headers=auth).json()
    assert d["status"] == "processed", d
    assert d["ocr_used"] is True
    text = client.get(f"/api/documents/{doc['id']}/text", headers=auth).json()["pages"][0]
    assert text["method"] == "ocr" and "4821" in text["text"] and text["ocr_confidence"] > 0.5


def test_scanned_pdf_routes_to_ocr(client, auth, upload):
    doc = upload(auth, "scanned.pdf", make_scanned_pdf(["Quarterly revenue grew by 15 percent", "Signed in Chennai on 3 March 2026"]))["documents"][0]
    d = client.get(f"/api/documents/{doc['id']}", headers=auth).json()
    assert d["status"] == "processed" and d["ocr_used"] is True
    page = client.get(f"/api/documents/{doc['id']}/text", headers=auth).json()["pages"][0]
    assert page["method"] == "ocr" and "revenue" in page["text"].lower()


def test_ocr_missing_dependency_gives_useful_error(client, auth, upload, monkeypatch):
    from app.services import ocr_service

    monkeypatch.setattr(ocr_service, "available_engine", lambda: None)
    monkeypatch.setattr(ocr_service, "_tesseract_info", lambda: (False, ""))
    monkeypatch.setattr(ocr_service, "_rapid", lambda: None)
    doc = upload(auth, "scan.png", make_text_image(["hello world scan"]))["documents"][0]
    d = client.get(f"/api/documents/{doc['id']}", headers=auth).json()
    assert d["status"] == "failed" and "OCR is unavailable" in d["error_message"]
    assert "/home" not in d["error_message"]


def test_file_validation(client, auth):
    def post(name, data):
        return client.post("/api/documents/upload", headers=auth, files=[("files", (name, data, "application/octet-stream"))]).json()

    assert "Unsupported file type" in post("malware.exe", b"MZ....")["errors"][0]["detail"]
    assert "not a valid PDF" in post("fake.pdf", b"this is not a pdf")["errors"][0]["detail"]
    assert "not a valid DOCX" in post("fake.docx", b"PK\x03\x04junk")["errors"][0]["detail"]
    assert "not a valid PNG" in post("fake.png", b"GIF89a....")["errors"][0]["detail"]
    assert "empty" in post("empty.txt", b"")["errors"][0]["detail"]
    assert "plain text" in post("bin.txt", b"abc\x00\x01\x02")["errors"][0]["detail"]
    assert client.get("/api/documents", headers=auth).json()["total"] == 0


def test_size_limit(client, auth, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "max_upload_mb", 1)
    r = client.post("/api/documents/upload", headers=auth, files=[("files", ("big.txt", b"a" * (1024 * 1024 + 10), "text/plain"))])
    assert r.status_code == 201 and "size limit" in r.json()["errors"][0]["detail"]


def test_multiple_files_and_partial_failure(client, auth):
    files = [("files", ("a.txt", REPORT_TEXT.encode(), "text/plain")), ("files", ("b.txt", INVOICE_TEXT.encode(), "text/plain")), ("files", ("c.exe", b"MZ", "x"))]
    body = client.post("/api/documents/upload", headers=auth, files=files).json()
    assert len(body["documents"]) == 2 and len(body["errors"]) == 1
    assert client.get("/api/documents", headers=auth).json()["total"] == 2


def test_filename_is_sanitized_and_not_used_on_disk(client, auth, upload):
    body = upload(auth, "../../etc/pass wd<script>.txt", b"Some harmless text content for testing the filename sanitizer. " * 3)
    doc = body["documents"][0]
    assert "/" not in doc["filename"] and "<" not in doc["filename"] and ".." not in doc["filename"].replace("(", "")
    from app.config import settings

    on_disk = [p.name for p in Path(settings.upload_dir).rglob("*") if p.is_file()]
    assert on_disk and all(len(n) == 36 and n.endswith(".txt") for n in on_disk)


def test_list_filter_search_and_details(client, auth, upload):
    upload(auth, "alpha-report.txt", REPORT_TEXT.encode())
    upload(auth, "beta-invoice.txt", INVOICE_TEXT.encode())
    r = client.get("/api/documents", headers=auth, params={"q": "invoice"}).json()
    assert r["total"] == 1 and r["items"][0]["filename"] == "beta-invoice.txt"
    assert client.get("/api/documents", headers=auth, params={"category": "Invoice"}).json()["total"] == 1
    assert client.get("/api/documents", headers=auth, params={"status": "failed"}).json()["total"] == 0
    assert client.get("/api/documents", headers=auth, params={"sort": "name"}).json()["items"][0]["filename"] == "alpha-report.txt"


def test_download_original_and_isolation(client, auth, auth_bob, upload):
    doc = upload(auth, "mine.txt", REPORT_TEXT.encode())["documents"][0]
    dl = client.get(f"/api/documents/{doc['id']}/download", headers=auth)
    assert dl.status_code == 200 and dl.content == REPORT_TEXT.encode()
    for method, path in [("get", ""), ("get", "/download"), ("get", "/text"), ("post", "/process"), ("delete", "")]:
        r = getattr(client, method)(f"/api/documents/{doc['id']}{path}", headers=auth_bob)
        assert r.status_code == 404, (method, path)
    assert client.get("/api/documents", headers=auth_bob).json()["total"] == 0
    assert client.get(f"/api/documents/{doc['id']}", headers=auth).status_code == 200


def test_reprocess_and_delete_cleans_everything(client, auth, upload):
    from app.config import settings
    from app.database import SessionLocal
    from app.models import Document, DocumentChunk, ExtractedEntity

    doc = upload(auth, "mine.txt", REPORT_TEXT.encode())["documents"][0]
    did = doc["id"]
    assert client.post(f"/api/documents/{did}/process", headers=auth).status_code == 202
    d = client.get(f"/api/documents/{did}", headers=auth).json()
    assert d["status"] == "processed" and d["chunk_count"] > 0
    vec = list(Path(settings.vector_dir).rglob("*.npz"))
    assert len(vec) == 1
    assert client.delete(f"/api/documents/{did}", headers=auth).status_code == 204
    assert client.get(f"/api/documents/{did}", headers=auth).status_code == 404
    assert not list(Path(settings.vector_dir).rglob("*.npz"))
    assert not [p for p in Path(settings.upload_dir).rglob("*") if p.is_file()]
    with SessionLocal() as db:
        assert db.query(Document).count() == 0 and db.query(DocumentChunk).count() == 0 and db.query(ExtractedEntity).count() == 0
