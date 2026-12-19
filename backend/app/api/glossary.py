from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..errors import AppError
from ..models import GlossaryRow
from ..schemas import GlossaryIn, GlossaryOut
from .deps import get_db

router = APIRouter()


@router.get("/glossary", response_model=list[GlossaryOut])
def list_glossary(db: Session = Depends(get_db)):
    return db.scalars(select(GlossaryRow).order_by(GlossaryRow.id)).all()


@router.post("/glossary", response_model=GlossaryOut, status_code=201)
def add_glossary(body: GlossaryIn, db: Session = Depends(get_db)):
    row = GlossaryRow(zh=body.zh.strip(), vi=body.vi.strip())
    db.add(row)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise AppError("DUPLICATE", "Từ này đã có trong bảng thuật ngữ.", 409) from e
    db.refresh(row)
    return row


@router.delete("/glossary/{gid}", status_code=204)
def delete_glossary(gid: int, db: Session = Depends(get_db)):
    row = db.get(GlossaryRow, gid)
    if not row:
        raise AppError("NOT_FOUND", "Không tìm thấy thuật ngữ.", 404)
    db.delete(row)
    db.commit()
    return Response(status_code=204)
