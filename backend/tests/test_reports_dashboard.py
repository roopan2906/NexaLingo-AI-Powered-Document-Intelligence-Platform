import csv
import io
import json
import zipfile

import pytest

from tests.conftest import INVOICE_TEXT, REPORT_TEXT


@pytest.mark.parametrize("fmt", ["pdf", "docx", "txt", "json", "csv"])
def test_report_generation_and_download(client, auth, processed_doc, fmt):
    doc = processed_doc(auth)
    r = client.post("/api/reports/generate", headers=auth, json={"document_id": doc["id"], "format": fmt})
    assert r.status_code == 201, r.text
    rep = r.json()
    dl = client.get(f"/api/reports/{rep['id']}/download", headers=auth)
    assert dl.status_code == 200 and len(dl.content) == rep["file_size"] > 200
    if fmt == "pdf":
        import pymupdf

        assert dl.content.startswith(b"%PDF")
        text = "".join(p.get_text() for p in pymupdf.open(stream=dl.content, filetype="pdf"))
        assert "phoenix.txt" in text and "Executive summary" in text and "Extracted entities" in text and "phoenix@acme.example" in text
    elif fmt == "docx":
        import docx

        d = docx.Document(io.BytesIO(dl.content))
        body = "\n".join(p.text for p in d.paragraphs)
        assert "Executive summary" in body and "Key findings" in body and len(d.tables) >= 2
        assert zipfile.is_zipfile(io.BytesIO(dl.content))
    elif fmt == "txt":
        t = dl.text
        assert "EXECUTIVE SUMMARY" in t and "KEY FINDINGS" in t and "KEYWORDS" in t and "IMPORTANT DATES" in t and "ACTION ITEMS" in t
    elif fmt == "json":
        j = dl.json()
        assert j["metadata"]["Document name"] == "phoenix.txt" and j["entities"]["EMAIL"] and j["key_findings"] and j["executive_summary"]["text"]
        assert j["analysis_info"]["Disclaimer"]
    else:
        rows = list(csv.reader(io.StringIO(dl.content.decode("utf-8-sig"))))
        assert rows[0][0] == "section" and any(r[0] == "entity:EMAIL" for r in rows) and any(r[0] == "key_finding" for r in rows)
    assert any(x["id"] == rep["id"] for x in client.get("/api/reports", headers=auth).json())


def test_report_permissions_and_delete(client, auth, auth_bob, processed_doc):
    doc = processed_doc(auth)
    assert client.post("/api/reports/generate", headers=auth_bob, json={"document_id": doc["id"], "format": "txt"}).status_code == 404
    rep = client.post("/api/reports/generate", headers=auth, json={"document_id": doc["id"], "format": "txt"}).json()
    assert client.get(f"/api/reports/{rep['id']}/download", headers=auth_bob).status_code == 404
    assert client.get("/api/reports", headers=auth_bob).json() == []
    assert client.delete(f"/api/reports/{rep['id']}", headers=auth_bob).status_code == 404
    assert client.delete(f"/api/reports/{rep['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/reports/{rep['id']}/download", headers=auth).status_code == 404
    assert client.post("/api/reports/generate", headers=auth, json={"document_id": doc["id"], "format": "exe"}).status_code == 422


def test_dashboard_empty_state_then_real_numbers(client, auth, processed_doc):
    ov = client.get("/api/dashboard/overview", headers=auth).json()
    assert ov == {"total_documents": 0, "processed_documents": 0, "total_summaries": 0, "total_questions": 0, "total_comparisons": 0, "total_entities": 0}
    an = client.get("/api/dashboard/analytics", headers=auth).json()
    assert sum(p["uploads"] for p in an["uploads_over_time"]) == 0 and an["type_distribution"] == [] and an["feature_usage"] == []

    a = processed_doc(auth, REPORT_TEXT, "a.txt")
    b = processed_doc(auth, INVOICE_TEXT, "b.txt")
    client.post("/api/summarization/generate", headers=auth, json={"document_id": a["id"], "summary_type": "short"})
    client.post("/api/chat/ask", headers=auth, json={"question": "What is the objective?", "document_ids": [a["id"]]})
    client.post("/api/chat/ask", headers=auth, json={"question": "What is the budget?", "document_ids": [a["id"]]})
    client.post("/api/comparison/compare", headers=auth, json={"document_a_id": a["id"], "document_b_id": b["id"]})
    ov = client.get("/api/dashboard/overview", headers=auth).json()
    assert ov["total_documents"] == 2 and ov["processed_documents"] == 2 and ov["total_summaries"] == 1
    assert ov["total_questions"] == 2 and ov["total_comparisons"] == 1 and ov["total_entities"] > 10
    an = client.get("/api/dashboard/analytics", headers=auth).json()
    assert sum(p["uploads"] for p in an["uploads_over_time"]) == 2
    assert an["type_distribution"] == [{"name": "txt", "value": 2}]
    assert {c["name"] for c in an["category_distribution"]} >= {"Invoice"}
    assert an["status_distribution"] == [{"name": "processed", "value": 2}]
    usage = {u["name"]: u["value"] for u in an["feature_usage"]}
    assert usage["Document chat"] == 2 and usage["Summarization"] == 1 and usage["Comparison"] == 1
    assert an["processing_stats"]["total_chunks"] > 0 and an["processing_stats"]["stage_avg_ms"]


def test_dashboard_is_per_user(client, auth, auth_bob, processed_doc):
    processed_doc(auth)
    assert client.get("/api/dashboard/overview", headers=auth_bob).json()["total_documents"] == 0
    assert client.get("/api/dashboard/overview", headers=auth).json()["total_documents"] == 1


def test_system_status_and_health(client, auth):
    assert client.get("/api/health").json()["status"] == "ok"
    s = client.get("/api/system/status", headers=auth).json()
    assert s["ai_mode"] == "lightweight" and s["ocr_engine"] in ("tesseract", "rapidocr", None)
    assert s["models"]["summarizer"]["state"] == "disabled" and s["vector_backend"] in ("faiss", "numpy")
    assert client.get("/api/system/status").status_code == 401


def test_error_responses_do_not_leak_internals(client, auth):
    r = client.get("/api/documents/999999", headers=auth)
    assert r.status_code == 404 and "Traceback" not in r.text and "/home" not in r.text
    r = client.post("/api/chat/ask", headers=auth, json={"question": "x", "document_ids": []})
    assert r.status_code == 422 and "detail" in r.json()
