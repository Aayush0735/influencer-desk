from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import DB, Editor
from app.config import get_settings
from app.models import Influencer, Upload
from app.services.imports import FIELDS, ImportProblem, guess_mapping, parse_file, validate_rows

router = APIRouter(prefix="/uploads", tags=["uploads"])


class Mapping(BaseModel):
    mapping: dict[str, str | None]


def read_limited(file: UploadFile) -> bytes:
    limit = get_settings().max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"The file is larger than {get_settings().max_upload_mb} MB.")
    return content


@router.post("", status_code=201)
def upload(file: UploadFile, db: DB, user: Editor) -> dict:
    try:
        columns, rows = parse_file(file.filename or "", read_limited(file))
    except ImportProblem as exc:
        raise HTTPException(422, str(exc)) from exc
    record = Upload(filename=(file.filename or "upload")[:255], columns=columns, rows=rows, created_by=user.id)
    db.add(record)
    db.flush()
    return {
        "id": record.id,
        "filename": record.filename,
        "columns": columns,
        "total_rows": len(rows),
        "preview": rows[:10],
        "mapping": guess_mapping(columns),
        "fields": FIELDS,
    }


@router.post("/{upload_id}/validate")
def validate(upload_id: int, body: Mapping, db: DB, user: Editor) -> dict:
    record = db.get(Upload, upload_id)
    if not record or (record.created_by != user.id and user.role != "admin"):
        raise HTTPException(404, "Upload not found.")
    try:
        result = validate_rows(record.columns, record.rows, body.mapping)
    except ImportProblem as exc:
        raise HTTPException(422, str(exc)) from exc
    names = [r["username"] for r in result["valid"]]
    known = db.scalar(select(func.count()).select_from(Influencer).where(Influencer.username.in_(names))) if names else 0
    warnings = [{"row": r["row"], "username": r["username"], "warnings": r["warnings"]} for r in result["valid"] if r["warnings"]]
    return {
        "total": result["total"],
        "valid_count": len(names),
        "invalid_count": len(result["invalid"]),
        "duplicate_count": len(result["duplicates"]),
        "already_in_database": known,
        "valid_sample": names[:50],
        "invalid": result["invalid"][:200],
        "duplicates": result["duplicates"][:200],
        "warnings": warnings[:200],
    }
