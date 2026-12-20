from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import AppError
from ..models import DialectPack
from ..schemas import DialectPackIn, DialectPackOut
from .deps import get_db

router = APIRouter()


@router.get("/dialect-packs", response_model=list[DialectPackOut])
def list_packs(db: Session = Depends(get_db)):
    return db.scalars(select(DialectPack).order_by(DialectPack.id)).all()


@router.post("/dialect-packs", response_model=DialectPackOut, status_code=201)
def create_pack(body: DialectPackIn, db: Session = Depends(get_db)):
    pack = DialectPack(name=body.name, rules=[rule.model_dump() for rule in body.rules])
    db.add(pack)
    db.commit()
    db.refresh(pack)
    return pack


def _pack(db: Session, pack_id: int) -> DialectPack:
    pack = db.get(DialectPack, pack_id)
    if not pack:
        raise AppError("NOT_FOUND", "Không tìm thấy bộ từ địa phương.", 404)
    return pack


@router.put("/dialect-packs/{pack_id}", response_model=DialectPackOut)
def update_pack(pack_id: int, body: DialectPackIn, db: Session = Depends(get_db)):
    pack = _pack(db, pack_id)
    pack.name = body.name
    pack.rules = [rule.model_dump() for rule in body.rules]
    db.commit()
    db.refresh(pack)
    return pack


@router.delete("/dialect-packs/{pack_id}", status_code=204)
def delete_pack(pack_id: int, db: Session = Depends(get_db)):
    db.delete(_pack(db, pack_id))
    db.commit()
    return Response(status_code=204)
