from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import GeneratedReport, User
from app.repositories.documents import get_owned_document, log_usage
from app.schemas.requests import ReportRequest
from app.services import report_generator as rg
from app.utils.files import safe_download_name

router = APIRouter(prefix="/api/reports", tags=["Reports"])


def _out(r: GeneratedReport) -> dict:
    return {"id": r.id, "document_id": r.document_id, "title": r.title, "format": r.format, "file_size": r.file_size, "created_at": r.created_at}


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate(body: ReportRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = get_owned_document(db, user.id, body.document_id)
    if doc.status != "processed":
        raise HTTPException(status.HTTP_409_CONFLICT, "The document has not finished processing yet.")
    data = rg.build_report_data(db, doc, body.title)
    name, size = rg.save_report(user.id, data, body.format)
    row = GeneratedReport(user_id=user.id, document_id=doc.id, title=data["title"], format=body.format, file_name=name, file_size=size)
    db.add(row)
    db.commit()
    db.refresh(row)
    log_usage(db, user.id, "report", doc.id)
    return _out(row)


@router.get("")
def list_reports(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(GeneratedReport).where(GeneratedReport.user_id == user.id).order_by(GeneratedReport.created_at.desc(), GeneratedReport.id.desc()))
    return [_out(r) for r in rows]


@router.get("/{report_id}/download")
def download(report_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(GeneratedReport).where(GeneratedReport.id == report_id, GeneratedReport.user_id == user.id))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    path = rg.report_path(user.id, row.file_name)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "The report file is no longer available.")
    return FileResponse(path, media_type=rg.MEDIA[row.format], filename=safe_download_name(f"{row.title[:80]}.{row.format}"))


@router.delete("/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(report_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.scalar(select(GeneratedReport).where(GeneratedReport.id == report_id, GeneratedReport.user_id == user.id))
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found.")
    rg.report_path(user.id, row.file_name).unlink(missing_ok=True)
    db.delete(row)
    db.commit()
