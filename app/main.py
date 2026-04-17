"""FastAPI application for the Zup Comic Inventory system."""
from __future__ import annotations

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from . import crud, models, schemas
from .database import Base, engine, get_db

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Zup Comic Inventory",
    description="Inventory management for comic books: CRUD, sales, reports, low-stock alerts.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _to_out(comic: models.Comic) -> schemas.ComicOut:
    return schemas.ComicOut(
        id=comic.id,
        title=comic.title,
        issue_number=comic.issue_number,
        quantity=comic.quantity,
        reorder_threshold=comic.reorder_threshold,
        unit_price=comic.unit_price,
        created_at=comic.created_at,
        updated_at=comic.updated_at,
        below_threshold=comic.quantity <= comic.reorder_threshold,
    )


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/comics", response_model=list[schemas.ComicOut])
def list_comics(
    below_threshold: bool = Query(False, description="Only return items at/under reorder level"),
    db: Session = Depends(get_db),
) -> list[schemas.ComicOut]:
    comics = crud.list_comics(db, below_threshold_only=below_threshold)
    return [_to_out(c) for c in comics]


@app.post("/api/comics", response_model=schemas.ComicOut, status_code=status.HTTP_201_CREATED)
def create_comic(payload: schemas.ComicCreate, db: Session = Depends(get_db)) -> schemas.ComicOut:
    try:
        comic = crud.create_comic(db, payload)
    except crud.ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _to_out(comic)


@app.get("/api/comics/{comic_id}", response_model=schemas.ComicOut)
def get_comic(comic_id: int, db: Session = Depends(get_db)) -> schemas.ComicOut:
    try:
        comic = crud.get_comic(db, comic_id)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return _to_out(comic)


@app.patch("/api/comics/{comic_id}", response_model=schemas.ComicOut)
def update_comic(
    comic_id: int, payload: schemas.ComicUpdate, db: Session = Depends(get_db)
) -> schemas.ComicOut:
    try:
        comic = crud.update_comic(db, comic_id, payload)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except crud.ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return _to_out(comic)


@app.post("/api/comics/{comic_id}/adjust", response_model=schemas.ComicOut)
def adjust_comic_quantity(
    comic_id: int, payload: schemas.QuantityAdjust, db: Session = Depends(get_db)
) -> schemas.ComicOut:
    try:
        comic = crud.adjust_quantity(db, comic_id, payload.delta)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except crud.InsufficientStockError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _to_out(comic)


@app.delete("/api/comics/{comic_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_comic(comic_id: int, db: Session = Depends(get_db)) -> None:
    try:
        crud.delete_comic(db, comic_id)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@app.post(
    "/api/comics/{comic_id}/sales",
    response_model=schemas.SaleOut,
    status_code=status.HTTP_201_CREATED,
)
def record_sale(
    comic_id: int, payload: schemas.SaleCreate, db: Session = Depends(get_db)
) -> schemas.SaleOut:
    try:
        sale = crud.record_sale(db, comic_id, payload)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except crud.InsufficientStockError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return schemas.SaleOut.model_validate(sale)


@app.get("/api/alerts", response_model=list[schemas.AlertOut])
def list_alerts(
    include_acknowledged: bool = Query(False),
    db: Session = Depends(get_db),
) -> list[schemas.AlertOut]:
    alerts = crud.list_alerts(db, include_acknowledged=include_acknowledged)
    return [schemas.AlertOut.model_validate(a) for a in alerts]


@app.post("/api/alerts/{alert_id}/acknowledge", response_model=schemas.AlertOut)
def acknowledge_alert(alert_id: int, db: Session = Depends(get_db)) -> schemas.AlertOut:
    try:
        alert = crud.acknowledge_alert(db, alert_id)
    except crud.NotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return schemas.AlertOut.model_validate(alert)


@app.get("/api/reports/inventory-value", response_model=schemas.InventoryValueReport)
def inventory_value(db: Session = Depends(get_db)) -> schemas.InventoryValueReport:
    return crud.inventory_value_report(db)


@app.get("/api/reports/top-sellers", response_model=schemas.TopSellersReport)
def top_sellers(
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
) -> schemas.TopSellersReport:
    return crud.top_sellers_report(db, limit=limit)


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(str(STATIC_DIR / "index.html"))
