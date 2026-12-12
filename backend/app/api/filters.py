from collections.abc import Sequence

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app.db import DB
from app.models import SavedFilter
from app.schemas import SavedFilterIn, SavedFilterOut, SavedFilterPatch

router = APIRouter(prefix="/api/filters", tags=["filters"])


def _get(db: DB, filter_id: int) -> SavedFilter:
    f = db.get(SavedFilter, filter_id)
    if not f:
        raise HTTPException(404, "Filter not found")
    return f


@router.get("", response_model=list[SavedFilterOut])
def list_filters(db: DB) -> Sequence[SavedFilter]:
    return db.scalars(select(SavedFilter).order_by(SavedFilter.name)).all()


@router.post("", response_model=SavedFilterOut, status_code=201)
def create_filter(body: SavedFilterIn, db: DB) -> SavedFilter:
    f = SavedFilter(**body.model_dump(mode="json"))
    db.add(f)
    db.commit()
    return f


@router.patch("/{filter_id}", response_model=SavedFilterOut)
def update_filter(filter_id: int, body: SavedFilterPatch, db: DB) -> SavedFilter:
    f = _get(db, filter_id)
    for k, v in body.model_dump(mode="json", exclude_none=True).items():
        setattr(f, k, v)
    db.commit()
    return f


@router.delete("/{filter_id}", status_code=204)
def delete_filter(filter_id: int, db: DB) -> None:
    db.delete(_get(db, filter_id))
    db.commit()
