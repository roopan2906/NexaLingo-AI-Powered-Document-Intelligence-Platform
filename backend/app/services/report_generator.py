"""Build and render analysis reports (PDF, DOCX, TXT, JSON, CSV)."""
import csv
import io
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Document, ExtractedEntity, Summary
from app.repositories.documents import page_tuples
from app.services import action_items as ai
from app.services import summarizer
from app.services.summarizer import SummarizationError

ENTITY_ORDER = ["PERSON", "ORGANIZATION", "LOCATION", "DATE", "MONEY", "PERCENT", "EMAIL", "PHONE", "PRODUCT", "TECHNICAL_TERM"]
EXT = {"pdf": "pdf", "docx": "docx", "txt": "txt", "json": "json", "csv": "csv"}
MEDIA = {
    "pdf": "application/pdf", "txt": "text/plain; charset=utf-8", "json": "application/json", "csv": "text/csv; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def build_report_data(db: Session, doc: Document, title: str | None = None) -> dict:
    pages = page_tuples(doc)
    ents = list(db.scalars(select(ExtractedEntity).where(ExtractedEntity.document_id == doc.id).order_by(ExtractedEntity.occurrences.desc())))
    grouped: dict[str, list[dict]] = {}
    for e in ents:
        grouped.setdefault(e.category, []).append({"text": e.text, "occurrences": e.occurrences, "pages": e.pages, "confidence": e.confidence, "method": e.method})
    existing = db.scalar(select(Summary).where(Summary.document_id == doc.id, Summary.summary_type == "executive").order_by(Summary.id.desc()))
    notes: list[str] = []
    executive, findings = None, []
    try:
        if existing:
            executive = {"text": existing.content, "engine": existing.engine, "source": "saved summary"}
        else:
            r = summarizer.summarize(pages, "executive", "medium")
            executive = {"text": r["content"], "engine": r["engine"], "source": "generated for this report"}
        kf = summarizer.summarize(pages, "key_findings", "medium")
        pgs = kf["meta"].get("source_pages", [])
        findings = [{"text": b, "page": pgs[i] if i < len(pgs) else None} for i, b in enumerate(kf["bullets"])]
    except SummarizationError as exc:
        notes.append(f"Summary sections omitted: {exc}")
    cat = doc.category
    return {
        "title": title or f"Analysis report: {doc.filename}",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "metadata": {
            "Document name": doc.filename, "File type": doc.file_type.upper(), "File size": f"{doc.file_size / 1024:.1f} KB", "Pages": doc.page_count,
            "Words": doc.word_count, "Language": doc.language or "unknown", "Uploaded": doc.created_at.strftime("%Y-%m-%d %H:%M UTC"),
            "OCR used": "Yes" if doc.ocr_used else "No",
        },
        "classification": None if cat is None else {"category": cat.category, "confidence": cat.confidence, "uncertain": cat.uncertain, "method": cat.method},
        "executive_summary": executive,
        "key_findings": findings,
        "keywords": doc.keywords or [],
        "entities": {k: grouped[k][:25] for k in ENTITY_ORDER if k in grouped},
        "important_dates": [{"date": e["text"], "pages": e["pages"]} for e in grouped.get("DATE", [])[:25]],
        "action_items": ai.extract_action_items(pages, limit=30),
        "analysis_info": {
            "NER engine": (doc.extraction_info or {}).get("ner_engine", "n/a"), "Embedding engine": (doc.extraction_info or {}).get("embedding_engine", "n/a"),
            "OCR engine": (doc.extraction_info or {}).get("ocr_engine", "not used"), "Summary engine": (executive or {}).get("engine", "n/a"),
            "Disclaimer": "Automatically generated analysis. Entities, categories and action items may be incomplete or inaccurate; verify against the source document.",
        },
        "notes": notes,
    }


def render(data: dict, fmt: str) -> bytes:
    return {"pdf": _pdf, "docx": _docx, "txt": _txt, "json": _json, "csv": _csv}[fmt](data)


def save_report(user_id: int, data: dict, fmt: str) -> tuple[str, int]:
    content = render(data, fmt)
    d = settings.report_dir / str(user_id)
    d.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{EXT[fmt]}"
    (d / name).write_bytes(content)
    return name, len(content)


def report_path(user_id: int, file_name: str) -> Path:
    return settings.report_dir / str(user_id) / Path(file_name).name


# ------------------------------------------------------------------ renderers
def _json(data: dict) -> bytes:
    return json.dumps(data, indent=2, ensure_ascii=False, default=str).encode("utf-8")


def _txt(data: dict) -> bytes:
    L = [data["title"].upper(), "=" * len(data["title"]), f"Generated: {data['generated_at']}", "", "DOCUMENT METADATA"]
    L += [f"  {k}: {v}" for k, v in data["metadata"].items()]
    if data["classification"]:
        c = data["classification"]
        L += ["", "CLASSIFICATION", f"  {c['category']} (confidence {c['confidence']:.0%}{', uncertain' if c['uncertain'] else ''}; method: {c['method']})"]
    if data["executive_summary"]:
        L += ["", "EXECUTIVE SUMMARY", data["executive_summary"]["text"]]
    if data["key_findings"]:
        L += ["", "KEY FINDINGS"] + [f"  - {f['text']}" + (f" [p. {f['page']}]" if f["page"] else "") for f in data["key_findings"]]
    if data["keywords"]:
        L += ["", "KEYWORDS", "  " + ", ".join(data["keywords"])]
    if data["entities"]:
        L += ["", "EXTRACTED ENTITIES"]
        for cat, items in data["entities"].items():
            L.append(f"  {cat}:")
            L += [f"    - {i['text']} (x{i['occurrences']}, conf {i['confidence']:.2f}, {i['method']})" for i in items]
    if data["important_dates"]:
        L += ["", "IMPORTANT DATES"] + [f"  - {d['date']} (pages: {', '.join(map(str, d['pages'])) or 'n/a'})" for d in data["important_dates"]]
    if data["action_items"]:
        L += ["", "ACTION ITEMS"] + [f"  - [{a['type']}] {a['task']} | owner: {a['assignee'] or 'not stated'} | deadline: {a['deadline'] or 'not stated'} | p. {a['page']} | {a['basis']}" for a in data["action_items"]]
    L += ["", "ANALYSIS INFORMATION"] + [f"  {k}: {v}" for k, v in data["analysis_info"].items()]
    L += [f"  Note: {n}" for n in data["notes"]]
    return "\n".join(L).encode("utf-8")


def _csv(data: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["section", "item", "detail", "pages", "confidence", "method"])

    def safe(v):
        v = "" if v is None else str(v)
        return "'" + v if v[:1] in ("=", "+", "-", "@") else v

    for k, v in data["metadata"].items():
        w.writerow(["metadata", k, safe(v), "", "", ""])
    if data["classification"]:
        c = data["classification"]
        w.writerow(["classification", c["category"], "uncertain" if c["uncertain"] else "", "", c["confidence"], c["method"]])
    if data["executive_summary"]:
        w.writerow(["executive_summary", "", safe(data["executive_summary"]["text"]), "", "", data["executive_summary"]["engine"]])
    for f in data["key_findings"]:
        w.writerow(["key_finding", safe(f["text"]), "", f["page"] or "", "", ""])
    for kw in data["keywords"]:
        w.writerow(["keyword", safe(kw), "", "", "", ""])
    for cat, items in data["entities"].items():
        for i in items:
            w.writerow([f"entity:{cat}", safe(i["text"]), f"x{i['occurrences']}", ";".join(map(str, i["pages"])), i["confidence"], i["method"]])
    for a in data["action_items"]:
        w.writerow(["action_item", safe(a["task"]), safe(f"owner={a['assignee'] or ''}; deadline={a['deadline'] or ''}; {a['basis']}"), a["page"], "", a["type"]])
    return buf.getvalue().encode("utf-8-sig")


def _docx(data: dict) -> bytes:
    import docx
    from docx.shared import Pt, RGBColor

    d = docx.Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(10.5)
    h = d.add_heading(data["title"], 0)
    h.runs[0].font.color.rgb = RGBColor(0x1E, 0x40, 0xAF)
    d.add_paragraph(f"Generated {data['generated_at']} by NexaLingo").runs[0].italic = True
    d.add_heading("Document metadata", 1)
    t = d.add_table(rows=0, cols=2)
    t.style = "Light Grid Accent 1"
    for k, v in data["metadata"].items():
        r = t.add_row().cells
        r[0].text, r[1].text = str(k), str(v)
    if data["classification"]:
        c = data["classification"]
        d.add_heading("Classification", 1)
        d.add_paragraph(f"{c['category']} — confidence {c['confidence']:.0%}" + (" (uncertain)" if c["uncertain"] else "") + f" · method: {c['method']}")
    if data["executive_summary"]:
        d.add_heading("Executive summary", 1)
        for para in data["executive_summary"]["text"].split("\n"):
            if para.strip() and para.strip().upper() != "EXECUTIVE SUMMARY":
                d.add_paragraph(para.strip())
    if data["key_findings"]:
        d.add_heading("Key findings", 1)
        for f in data["key_findings"]:
            d.add_paragraph(f["text"] + (f"  [p. {f['page']}]" if f["page"] else ""), style="List Bullet")
    if data["keywords"]:
        d.add_heading("Keywords", 1)
        d.add_paragraph(", ".join(data["keywords"]))
    if data["entities"]:
        d.add_heading("Extracted entities", 1)
        t = d.add_table(rows=1, cols=5)
        t.style = "Light Grid Accent 1"
        for i, hd in enumerate(["Category", "Entity", "Count", "Pages", "Confidence"]):
            t.rows[0].cells[i].text = hd
        for cat, items in data["entities"].items():
            for it in items:
                r = t.add_row().cells
                r[0].text, r[1].text, r[2].text, r[3].text, r[4].text = cat, it["text"], str(it["occurrences"]), ", ".join(map(str, it["pages"][:6])), f"{it['confidence']:.2f} ({it['method']})"
    if data["action_items"]:
        d.add_heading("Action items and deadlines", 1)
        t = d.add_table(rows=1, cols=5)
        t.style = "Light Grid Accent 1"
        for i, hd in enumerate(["Task", "Owner", "Deadline", "Page", "Basis"]):
            t.rows[0].cells[i].text = hd
        for a in data["action_items"]:
            r = t.add_row().cells
            r[0].text, r[1].text, r[2].text, r[3].text, r[4].text = a["task"], a["assignee"] or "not stated", a["deadline"] or "not stated", str(a["page"]), a["basis"]
    d.add_heading("Analysis information", 1)
    for k, v in data["analysis_info"].items():
        d.add_paragraph(f"{k}: {v}")
    for n in data["notes"]:
        d.add_paragraph(f"Note: {n}")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _pdf(data: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    brand = colors.HexColor("#1E40AF")
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=13)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#475569"))
    h1 = ParagraphStyle("h1", parent=ss["Heading2"], textColor=brand, spaceBefore=12, spaceAfter=4, fontSize=13)
    title = ParagraphStyle("t", parent=ss["Title"], textColor=brand, fontSize=20, alignment=0)

    def P(t, st=body):
        return Paragraph(escape(str(t)).replace("\n", "<br/>"), st)

    def table(rows, widths, header=True):
        t = Table([[P(c, small if header else body) if not isinstance(c, Paragraph) else c for c in r] for r in rows], colWidths=widths, repeatRows=1 if header else 0)
        style = [("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")])]
        if header:
            style += [("BACKGROUND", (0, 0), (-1, 0), brand), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
        t.setStyle(TableStyle(style))
        return t

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(2 * cm, 1.2 * cm, "NexaLingo — AI-generated analysis; verify against the source document")
        canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {doc_.page}")
        canvas.restoreState()

    story = [P(data["title"], title), P(f"Generated {data['generated_at']}", small), Spacer(1, 8), P("Document metadata", h1)]
    story.append(table([[k, v] for k, v in data["metadata"].items()], [4.5 * cm, 12.5 * cm], header=False))
    if data["classification"]:
        c = data["classification"]
        story += [P("Classification", h1), P(f"{c['category']} — confidence {c['confidence']:.0%}" + (" (uncertain)" if c["uncertain"] else "") + f" · {c['method']}")]
    if data["executive_summary"]:
        story.append(P("Executive summary", h1))
        for para in data["executive_summary"]["text"].split("\n"):
            if para.strip() and para.strip().upper() != "EXECUTIVE SUMMARY":
                story.append(P(para.strip()))
        story.append(P(f"Engine: {data['executive_summary']['engine']}", small))
    if data["key_findings"]:
        story.append(P("Key findings", h1))
        story += [P("• " + f["text"] + (f"  [p. {f['page']}]" if f["page"] else "")) for f in data["key_findings"]]
    if data["keywords"]:
        story += [P("Keywords", h1), P(", ".join(data["keywords"]))]
    if data["entities"]:
        story.append(P("Extracted entities", h1))
        rows = [["Category", "Entity", "Count", "Pages", "Confidence"]]
        for cat, items in data["entities"].items():
            rows += [[cat, i["text"], i["occurrences"], ", ".join(map(str, i["pages"][:6])), f"{i['confidence']:.2f} ({i['method']})"] for i in items]
        story.append(table(rows, [3 * cm, 6.2 * cm, 1.4 * cm, 2.4 * cm, 4 * cm]))
    if data["action_items"]:
        story.append(P("Action items and deadlines", h1))
        rows = [["Task", "Owner", "Deadline", "Page", "Basis"]] + [[a["task"], a["assignee"] or "not stated", a["deadline"] or "not stated", a["page"], a["basis"]] for a in data["action_items"]]
        story.append(table(rows, [7 * cm, 3 * cm, 3 * cm, 1.2 * cm, 2.2 * cm]))
    story.append(P("Analysis information", h1))
    story += [P(f"{k}: {v}", small) for k, v in data["analysis_info"].items()] + [P(f"Note: {n}", small) for n in data["notes"]]
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=1.8 * cm, bottomMargin=2 * cm, title=data["title"], author="NexaLingo").build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
