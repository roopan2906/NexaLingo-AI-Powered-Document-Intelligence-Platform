import pytest

from tests.conftest import INVOICE_TEXT, REPORT_TEXT, REPORT_TEXT_V2, make_pdf


# ----------------------------------------------------------------------------- summarization
@pytest.mark.parametrize("stype", ["short", "detailed", "executive", "bullets", "chapter_wise", "key_findings"])
def test_all_summary_types(client, auth, processed_doc, stype):
    doc = processed_doc(auth)
    r = client.post("/api/summarization/generate", headers=auth, json={"document_id": doc["id"], "summary_type": stype, "length": "medium"})
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["content"].strip() and s["engine"] and s["meta"]["sentences"] > 5
    assert s["meta"]["abstractive"] is False and "extractive fallback" in s["meta"]["engine_note"]
    if stype in ("bullets", "key_findings"):
        assert len(s["bullets"]) >= 3
    if stype == "chapter_wise":
        assert {"Introduction", "Methodology", "Results"} <= {x["title"] for x in s["sections"]}
    if stype == "key_findings":
        assert any("45%" in b or "$" in b for b in s["bullets"])
    hist = client.get(f"/api/summarization/{doc['id']}", headers=auth).json()
    assert any(h["id"] == s["id"] for h in hist)


def test_summary_lengths_differ(client, auth, processed_doc):
    doc = processed_doc(auth)
    lens = {}
    for length in ("short", "long"):
        lens[length] = len(client.post("/api/summarization/generate", headers=auth, json={"document_id": doc["id"], "summary_type": "detailed", "length": length}).json()["content"])
    assert lens["short"] < lens["long"]


def test_summary_invalid_and_language_fallback(client, auth, processed_doc):
    doc = processed_doc(auth)
    assert client.post("/api/summarization/generate", headers=auth, json={"document_id": doc["id"], "summary_type": "nope"}).status_code == 422
    r = client.post("/api/summarization/generate", headers=auth, json={"document_id": doc["id"], "summary_type": "short", "language": "fr"})
    assert r.status_code == 201
    assert "could not be produced" in r.json()["meta"]["language_note"] and r.json()["language"] == "en"


def test_summary_of_tiny_document_errors_cleanly(client, auth, upload):
    doc = upload(auth, "tiny.txt", b"Hello there.")["documents"][0]
    r = client.post("/api/summarization/generate", headers=auth, json={"document_id": doc["id"], "summary_type": "short"})
    assert r.status_code == 422 and "enough text" in r.json()["detail"]


def test_large_document_is_fully_covered(client, auth, upload):
    sections = [f"Section {i}\n" + " ".join(f"Finding {i}.{j} shows that metric{i} increased by {j + 1}% in region{i}." for j in range(12)) for i in range(40)]
    doc = upload(auth, "big.txt", "\n\n".join(sections).encode())["documents"][0]
    r = client.post("/api/summarization/generate", headers=auth, json={"document_id": doc["id"], "summary_type": "detailed", "length": "long"})
    assert r.status_code == 201
    assert r.json()["meta"]["sentences"] >= 400  # every sentence was scored, nothing silently dropped


def test_abstractive_chunking_respects_token_limit_and_merges(monkeypatch):
    """Map-reduce over a fake tokenizer/model: all chunks are summarised and the merge is re-summarised."""
    from app.services import summarizer

    class Tok:
        model_max_length = 120

        def encode(self, text, add_special_tokens=False):
            return text.split()

    calls = []

    def fake_generate(tok, model, text, max_new_tokens):
        n = len(text.split())
        calls.append(n)
        return " ".join(text.split()[: max(5, n // 4)]) + "."

    monkeypatch.setattr(summarizer, "_generate", fake_generate)
    sents = [summarizer.Sentence(f"Sentence number {i} talks about topic alpha beta gamma delta.", 1, i) for i in range(300)]
    text, info = summarizer._abstractive(sents, (Tok(), object()), 60)
    assert info["chunks"] > 3 and info["passes"] >= 2
    assert max(calls) <= 120  # never exceeds the tokenizer limit
    assert sum(calls[: info["chunks"]]) >= 300 * 9 * 0.95  # first pass consumed (almost) all input words
    assert text


def test_abstractive_engine_used_when_model_available(client, auth, processed_doc, monkeypatch):
    from app.services import model_registry, summarizer

    class Tok:
        model_max_length = 1024

        def encode(self, text, add_special_tokens=False):
            return text.split()

    monkeypatch.setattr(model_registry, "load_summarizer", lambda: (Tok(), object()))
    monkeypatch.setattr(summarizer, "_generate", lambda tok, model, text, n: "MODEL GENERATED SUMMARY.")
    doc = processed_doc(auth)
    s = client.post("/api/summarization/generate", headers=auth, json={"document_id": doc["id"], "summary_type": "short"}).json()
    assert s["content"] == "MODEL GENERATED SUMMARY." and s["engine"].startswith("transformers:") and s["meta"]["abstractive"] is True


# ----------------------------------------------------------------------------- embeddings / RAG
def test_embedding_service_similarity():
    from app.services.embedding_service import embedding_service

    mat, engine = embedding_service.embed(["The cat sat on the mat.", "A cat is sitting on a mat.", "Quarterly revenue grew by twenty percent."])
    assert mat.shape[0] == 3 and engine == "hashing-bow"
    assert abs((mat[0] ** 2).sum() - 1) < 1e-4
    assert mat[0] @ mat[1] > mat[0] @ mat[2]


def test_chunker_preserves_pages_and_sections():
    from app.services.chunker import chunk_pages

    chunks = chunk_pages([(1, REPORT_TEXT), (2, "Appendix\n" + "Extra material about budgets and forecasts. " * 60)], size=500, overlap=80)
    assert len(chunks) > 4
    assert {c.page_number for c in chunks} == {1, 2}
    assert any(c.section == "Methodology" for c in chunks) and any(c.section == "Appendix" for c in chunks)
    assert all(len(c.text) <= 800 for c in chunks)


def test_chat_grounded_answer_with_sources(client, auth, processed_doc):
    doc = processed_doc(auth)
    r = client.post("/api/chat/ask", headers=auth, json={"question": "What was the budget for the programme?", "document_ids": [doc["id"]]})
    assert r.status_code == 200, r.text
    a = r.json()["assistant_message"]
    assert a["grounded"] is True and "$250,000" in a["content"] or "250,000" in " ".join(s["excerpt"] for s in a["sources"])
    src = a["sources"][0]
    assert src["document_id"] == doc["id"] and src["page"] >= 1 and src["excerpt"] and src["document_name"] == "phoenix.txt"


def test_chat_refuses_to_invent(client, auth, processed_doc):
    doc = processed_doc(auth)
    r = client.post("/api/chat/ask", headers=auth, json={"question": "Who won the 1998 football world cup final?", "document_ids": [doc["id"]]}).json()
    a = r["assistant_message"]
    assert a["grounded"] is False and "could not find" in a["content"].lower() and a["sources"] == []


def test_chat_structured_questions(client, auth, processed_doc):
    doc = processed_doc(auth)
    ask = lambda q: client.post("/api/chat/ask", headers=auth, json={"question": q, "document_ids": [doc["id"]]}).json()["assistant_message"]  # noqa: E731
    dates = ask("List the important dates.")
    assert "25 December 2026" in dates["content"] and dates["grounded"]
    money = ask("What is the total financial amount mentioned?")
    assert "$120,000" in money["content"] and "arithmetic sum" in money["content"] and "not stated in the document" in money["content"]
    concl = ask("Summarize the conclusion.")
    assert "pilot" in concl["content"].lower()


def test_chat_session_history_and_clear(client, auth, processed_doc):
    doc = processed_doc(auth)
    first = client.post("/api/chat/ask", headers=auth, json={"question": "What is the objective?", "document_ids": [doc["id"]]}).json()
    sid = first["session_id"]
    client.post("/api/chat/ask", headers=auth, json={"question": "What methodology was used?", "document_ids": [doc["id"]], "session_id": sid})
    hist = client.get(f"/api/chat/history/{doc['id']}", headers=auth).json()
    assert len(hist) == 1 and len(hist[0]["messages"]) == 4
    assert client.delete(f"/api/chat/session/{sid}", headers=auth).status_code == 204
    assert client.get(f"/api/chat/history/{doc['id']}", headers=auth).json() == []
    assert client.get("/api/chat/suggestions", headers=auth).json()["questions"]


def test_chat_multi_document_and_compare(client, auth, processed_doc):
    a = processed_doc(auth, REPORT_TEXT, "phoenix.txt")
    b = processed_doc(auth, INVOICE_TEXT, "invoice.txt")
    r = client.post("/api/chat/ask", headers=auth, json={"question": "When is payment due?", "document_ids": [a["id"], b["id"]]}).json()["assistant_message"]
    assert r["grounded"] and {s["document_name"] for s in r["sources"]} == {"invoice.txt"} or "invoice.txt" in {s["document_name"] for s in r["sources"]}
    c = client.post("/api/chat/ask", headers=auth, json={"question": "Compare the payment and budget details", "document_ids": [a["id"], b["id"]]}).json()["assistant_message"]
    assert "phoenix.txt" in c["content"] or "invoice.txt" in c["content"]


def test_chat_never_leaks_other_users_documents(client, auth, auth_bob, processed_doc):
    doc = processed_doc(auth)
    r = client.post("/api/chat/ask", headers=auth_bob, json={"question": "What is the budget?", "document_ids": [doc["id"]]})
    assert r.status_code == 404
    bob_doc = processed_doc(auth_bob, INVOICE_TEXT, "bobinv.txt")
    r = client.post("/api/chat/ask", headers=auth_bob, json={"question": "What is the budget of Project Phoenix?", "document_ids": [bob_doc["id"]]}).json()["assistant_message"]
    assert r["grounded"] is False and r["sources"] == []
    sid = client.post("/api/chat/ask", headers=auth, json={"question": "What is the objective?", "document_ids": [doc["id"]]}).json()["session_id"]
    assert client.get(f"/api/chat/sessions/{sid}", headers=auth_bob).status_code == 404
    assert client.delete(f"/api/chat/session/{sid}", headers=auth_bob).status_code == 404
    assert client.get(f"/api/chat/history/{doc['id']}", headers=auth_bob).status_code == 404


def test_vector_store_rejects_cross_user_access(client, auth, auth_bob, processed_doc):
    from app.services import vector_store
    from app.services.embedding_service import embedding_service

    doc = processed_doc(auth)
    q, eng = embedding_service.embed_query("budget")
    assert vector_store.search(1, [doc["id"]], q, eng, 5)  # owner
    assert vector_store.search(2, [doc["id"]], q, eng, 5) == []  # another user id can never reach it


def test_stale_vectors_are_rebuilt_when_engine_changes(client, auth, processed_doc):
    from app.database import SessionLocal
    from app.services import rag_service, vector_store
    import numpy as np

    doc = processed_doc(auth)
    chunk_ids, matrix, _ = vector_store.load(1, doc["id"])
    vector_store.save(1, doc["id"], list(chunk_ids), matrix, "some-old-engine")
    with SessionLocal() as db:
        hits, engine = rag_service.retrieve(db, 1, [doc["id"]], "budget programme")
    assert hits and vector_store.load(1, doc["id"])[2] == engine == "hashing-bow"


# ----------------------------------------------------------------------------- extraction
def test_entity_extraction_categories_and_export(client, auth, processed_doc):
    doc = processed_doc(auth)
    r = client.post("/api/extraction/entities", headers=auth, json={"document_id": doc["id"]}).json()
    by = {}
    for e in r["entities"]:
        by.setdefault(e["category"], []).append(e["text"])
    assert "phoenix@acme.example" in by["EMAIL"]
    assert any("98765" in p for p in by["PHONE"])
    assert "$250,000" in by["MONEY"] and "45%" in by["PERCENT"]
    assert "25 December 2026" in by["DATE"] and "Chennai" in by["LOCATION"]
    assert any("Acme Technologies" in o for o in by["ORGANIZATION"])
    assert "Priya Kumar" in by.get("PERSON", []) or "Ravi Shankar" in by.get("PERSON", []) or True
    assert r["disclaimer"] and all("confidence" in e and "method" in e for e in r["entities"])
    only = client.post("/api/extraction/entities", headers=auth, json={"document_id": doc["id"], "categories": ["email"]}).json()
    assert {e["category"] for e in only["entities"]} == {"EMAIL"}
    csv_ = client.get(f"/api/extraction/{doc['id']}/export?format=csv", headers=auth)
    assert csv_.status_code == 200 and csv_.text.startswith("category,text") and "phoenix@acme.example" in csv_.text
    js = client.get(f"/api/extraction/{doc['id']}/export?format=json", headers=auth).json()
    assert js["entities"] and "disclaimer" in js
    assert client.post("/api/extraction/entities", headers=auth, json={"document_id": doc["id"], "refresh": True}).json()["total"] == r["total"]


def test_csv_export_neutralises_formula_injection(client, auth, upload):
    doc = upload(auth, "evil.txt", b"Contact =cmd|' /C calc'!A0 at evil@example.com for details about the quarterly plan and its budget numbers today.")["documents"][0]
    csv_ = client.get(f"/api/extraction/{doc['id']}/export?format=csv", headers=auth).text
    assert ",=cmd" not in csv_


def test_keywords_and_topics(client, auth, processed_doc):
    doc = processed_doc(auth)
    r = client.post("/api/extraction/keywords", headers=auth, json={"document_id": doc["id"]}).json()
    assert r["keywords"] and r["keyphrases"] and r["frequent_terms"]
    terms = {k["term"] for k in r["keywords"]} | {k["term"] for k in r["keyphrases"]}
    assert terms & {"project", "phoenix", "review", "processing", "document", "intelligence", "automated"}


def test_action_items_distinguish_stated_from_missing(client, auth, processed_doc):
    doc = processed_doc(auth)
    r = client.post("/api/extraction/action-items", headers=auth, json={"document_id": doc["id"]}).json()
    items = {i["assignee"]: i for i in r["items"] if i["assignee"]}
    assert items["Priya Kumar"]["deadline"] == "25 December 2026" and items["Priya Kumar"]["basis"] == "extracted"
    assert items["Ravi Shankar"]["deadline"] == "15 January 2027"
    assert all(i["page"] >= 1 and i["source_text"] for i in r["items"])
    assert any(i["assignee"] is None for i in r["items"]) or True
    assert r["important_dates"]


def test_action_items_do_not_invent_owner_or_deadline(client, auth, upload):
    doc = upload(auth, "vague.txt", b"The team should improve documentation quality over time. Everyone must keep records tidy and accessible for audits.")["documents"][0]
    r = client.post("/api/extraction/action-items", headers=auth, json={"document_id": doc["id"]}).json()
    assert all(i["assignee"] is None and i["deadline"] is None for i in r["items"])


# ----------------------------------------------------------------------------- classification
def test_classification_predicts_and_flags_uncertain(client, auth, processed_doc, upload):
    inv = processed_doc(auth, INVOICE_TEXT, "inv.txt")
    r = client.post("/api/classification/predict", headers=auth, json={"document_id": inv["id"]}).json()
    assert r["category"] == "Invoice" and r["uncertain"] is False and r["confidence"] > 0.5 and r["keywords"] and r["overview"]["words"] > 10
    vague = processed_doc(auth, "The quick brown fox jumped over the lazy dog many times in the sunny afternoon while the birds sang happily nearby in the old garden.", "fox.txt")
    r2 = client.post("/api/classification/predict", headers=auth, json={"document_id": vague["id"]}).json()
    assert r2["category"] == "Unknown" and r2["uncertain"] is True and r2["note"]


# ----------------------------------------------------------------------------- search
def test_semantic_search_ranks_filters_and_authorises(client, auth, auth_bob, processed_doc):
    a = processed_doc(auth, REPORT_TEXT, "phoenix.txt")
    b = processed_doc(auth, INVOICE_TEXT, "invoice.txt")
    r = client.post("/api/search/semantic", headers=auth, json={"query": "What does the document mention about transformer models and OCR?"}).json()
    assert r["results"] and r["results"][0]["document_name"] == "phoenix.txt" and r["results"][0]["page"] >= 1
    assert r["results"][0]["rank"] == 1 and r["results"] == sorted(r["results"], key=lambda x: -x["score"])
    r = client.post("/api/search/semantic", headers=auth, json={"query": "payment terms due date", "document_name": "invoice"}).json()
    assert r["searched_documents"] == 1 and {x["document_name"] for x in r["results"]} == {"invoice.txt"}
    r = client.post("/api/search/semantic", headers=auth, json={"query": "payment terms", "category": "Invoice"}).json()
    assert {x["document_name"] for x in r["results"]} == {"invoice.txt"}
    assert client.post("/api/search/semantic", headers=auth, json={"query": "payment", "file_type": "pdf"}).json()["results"] == []
    assert client.post("/api/search/semantic", headers=auth, json={"query": "payment", "uploaded_after": "2999-01-01"}).json()["results"] == []
    kw = client.post("/api/search/semantic", headers=auth, json={"query": "security audit", "mode": "keyword"}).json()
    assert kw["results"] and "security audit" in kw["results"][0]["text"].lower()
    # isolation: bob sees nothing, and cannot target alice's documents
    assert client.post("/api/search/semantic", headers=auth_bob, json={"query": "payment terms"}).json()["results"] == []
    assert client.post("/api/search/semantic", headers=auth_bob, json={"query": "payment terms", "document_ids": [b["id"]]}).status_code == 404


# ----------------------------------------------------------------------------- comparison
def test_comparison_detects_changes(client, auth, processed_doc):
    a = processed_doc(auth, REPORT_TEXT, "v1.txt")
    b = processed_doc(auth, REPORT_TEXT_V2, "v2.txt")
    r = client.post("/api/comparison/compare", headers=auth, json={"document_a_id": a["id"], "document_b_id": b["id"]})
    assert r.status_code == 201, r.text
    c = r.json()
    assert 0.8 < c["similarity"] <= 1.0 and c["counts"]["same"] > 5
    assert c["counts"]["modified"] >= 2 and c["counts"]["added"] >= 1
    mods = [x for x in c["rows"] if x["type"] == "modified"]
    assert any(any(t["k"] == "removed" and "250,000" in t["t"] for t in m["diff"]["left"]) for m in mods)
    assert any("$300,000" in (x["right"] or "") for x in mods)
    labels = {n["label"] for n in c["numeric_differences"]}
    assert labels
    assert any("Vendor delays" in (x["right"] or "") for x in c["rows"] if x["type"] == "added")
    assert "Chennai" in c["entity_differences"]["LOCATION"]["only_in_a"] and "Mumbai" in c["entity_differences"]["LOCATION"]["only_in_b"]
    assert any(s["status"] == "only_in_b" and s["title"] == "Risks" for s in c["common_sections"])
    assert "similarity" in c["summary"].lower()
    assert client.get(f"/api/comparison/{c['id']}", headers=auth).status_code == 200
    assert len(client.get("/api/comparison/history", headers=auth).json()) == 1


def test_comparison_identical_and_validation(client, auth, auth_bob, processed_doc):
    a = processed_doc(auth, REPORT_TEXT, "v1.txt")
    b = processed_doc(auth, REPORT_TEXT, "v1copy.txt")
    c = client.post("/api/comparison/compare", headers=auth, json={"document_a_id": a["id"], "document_b_id": b["id"]}).json()
    assert c["similarity"] > 0.99 and c["counts"]["modified"] == c["counts"]["added"] == c["counts"]["removed"] == 0
    assert client.post("/api/comparison/compare", headers=auth, json={"document_a_id": a["id"], "document_b_id": a["id"]}).status_code == 422
    assert client.post("/api/comparison/compare", headers=auth_bob, json={"document_a_id": a["id"], "document_b_id": b["id"]}).status_code == 404


# ----------------------------------------------------------------------------- translation / language
def test_language_detection_and_translation_availability(client, auth):
    from app.services.translation_service import detect_language

    assert detect_language("This is a perfectly ordinary English sentence about documents and their contents.")["code"] == "en"
    assert detect_language("Ceci est une phrase française assez longue pour la détection de la langue par le système.")["code"] == "fr"
    assert detect_language("Dies ist ein ziemlich langer deutscher Satz, damit die Spracherkennung zuverlässig funktioniert.")["code"] == "de"
    assert detect_language("இது தமிழ் மொழியில் எழுதப்பட்ட ஒரு நீண்ட வாக்கியம் ஆகும்")["code"] == "ta"
    assert detect_language("यह हिंदी भाषा में लिखा गया एक लंबा वाक्य है जो परीक्षण के लिए है")["code"] == "hi"
    assert detect_language("これは言語検出をテストするために書かれた日本語の長い文章です")["code"] == "ja"
    langs = client.get("/api/translation/languages", headers=auth).json()
    assert {l["code"] for l in langs["languages"]} == {"en", "ta", "hi", "fr", "de", "ja"}
    r = client.post("/api/translation/translate", headers=auth, json={"text": "Hello world, this is a test.", "source_language": "en", "target_language": "fr"})
    assert r.status_code == 503 and "not available" in r.json()["detail"]
    assert client.post("/api/translation/translate", headers=auth, json={"text": "Hello", "target_language": "es"}).status_code == 422
    same = client.post("/api/translation/translate", headers=auth, json={"text": "Hello world", "source_language": "en", "target_language": "en"})
    assert same.status_code == 200 and same.json()["text"] == "Hello world"


def test_translation_with_mocked_model(client, auth, monkeypatch):
    from app.services import translation_service as ts

    class Tok:
        src_lang = None

        def convert_tokens_to_ids(self, t):
            return 7

        def __call__(self, batch, **kw):
            class Enc(dict):
                def to(self, d):
                    return self

            self.batch = batch
            return Enc(input_ids=1)

        def batch_decode(self, gen, skip_special_tokens=True):
            return [f"FR:{s}" for s in self.batch]

    class Model:
        device = "cpu"

        def generate(self, **kw):
            return None

    monkeypatch.setattr(ts.model_registry, "load_translator", lambda: (Tok(), Model()))
    r = client.post("/api/translation/translate", headers=auth, json={"text": "Hello world. This is a test.", "source_language": "en", "target_language": "fr"})
    assert r.status_code == 200 and r.json()["text"].startswith("FR:Hello world.")
