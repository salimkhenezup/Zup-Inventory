"""Database operations for comics, sales, alerts, and reports."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models, schemas
from .notifications import check_and_record_low_stock


class NotFoundError(Exception):
    pass


class ConflictError(Exception):
    pass


class InsufficientStockError(Exception):
    pass


def list_comics(db: Session, *, below_threshold_only: bool = False) -> list[models.Comic]:
    stmt = select(models.Comic)
    if below_threshold_only:
        stmt = stmt.where(models.Comic.quantity <= models.Comic.reorder_threshold)
    stmt = stmt.order_by(models.Comic.title, models.Comic.issue_number)
    return list(db.execute(stmt).scalars())


def get_comic(db: Session, comic_id: int) -> models.Comic:
    comic = db.get(models.Comic, comic_id)
    if comic is None:
        raise NotFoundError(f"Comic with id {comic_id} not found")
    return comic


def create_comic(db: Session, payload: schemas.ComicCreate) -> models.Comic:
    existing = (
        db.query(models.Comic)
        .filter(
            models.Comic.title == payload.title,
            models.Comic.issue_number == payload.issue_number,
        )
        .first()
    )
    if existing is not None:
        raise ConflictError(
            f"Comic '{payload.title}' issue '{payload.issue_number}' already exists"
        )

    comic = models.Comic(**payload.model_dump())
    db.add(comic)
    db.flush()
    check_and_record_low_stock(db, comic)
    db.commit()
    db.refresh(comic)
    return comic


def update_comic(db: Session, comic_id: int, payload: schemas.ComicUpdate) -> models.Comic:
    comic = get_comic(db, comic_id)
    data = payload.model_dump(exclude_unset=True)

    new_title = data.get("title", comic.title)
    new_issue = data.get("issue_number", comic.issue_number)
    if (new_title, new_issue) != (comic.title, comic.issue_number):
        clash = (
            db.query(models.Comic)
            .filter(
                models.Comic.title == new_title,
                models.Comic.issue_number == new_issue,
                models.Comic.id != comic_id,
            )
            .first()
        )
        if clash is not None:
            raise ConflictError(
                f"Another comic with title '{new_title}' issue '{new_issue}' exists"
            )

    for field, value in data.items():
        setattr(comic, field, value)
    db.flush()
    check_and_record_low_stock(db, comic)
    db.commit()
    db.refresh(comic)
    return comic


def adjust_quantity(db: Session, comic_id: int, delta: int) -> models.Comic:
    comic = get_comic(db, comic_id)
    new_qty = comic.quantity + delta
    if new_qty < 0:
        raise InsufficientStockError(
            f"Cannot reduce quantity below 0 (current: {comic.quantity}, delta: {delta})"
        )
    comic.quantity = new_qty
    db.flush()
    check_and_record_low_stock(db, comic)
    db.commit()
    db.refresh(comic)
    return comic


def delete_comic(db: Session, comic_id: int) -> None:
    comic = get_comic(db, comic_id)
    db.delete(comic)
    db.commit()


def record_sale(db: Session, comic_id: int, payload: schemas.SaleCreate) -> models.Sale:
    comic = get_comic(db, comic_id)
    if payload.quantity_sold > comic.quantity:
        raise InsufficientStockError(
            f"Only {comic.quantity} in stock; cannot sell {payload.quantity_sold}"
        )
    unit_price = payload.unit_price if payload.unit_price is not None else comic.unit_price

    sale = models.Sale(
        comic_id=comic.id,
        quantity_sold=payload.quantity_sold,
        unit_price=unit_price,
    )
    comic.quantity -= payload.quantity_sold
    db.add(sale)
    db.flush()
    check_and_record_low_stock(db, comic)
    db.commit()
    db.refresh(sale)
    return sale


def list_alerts(db: Session, *, include_acknowledged: bool = False) -> list[models.Alert]:
    stmt = select(models.Alert)
    if not include_acknowledged:
        stmt = stmt.where(models.Alert.acknowledged.is_(False))
    stmt = stmt.order_by(models.Alert.created_at.desc())
    return list(db.execute(stmt).scalars())


def acknowledge_alert(db: Session, alert_id: int) -> models.Alert:
    alert = db.get(models.Alert, alert_id)
    if alert is None:
        raise NotFoundError(f"Alert with id {alert_id} not found")
    alert.acknowledged = True
    db.commit()
    db.refresh(alert)
    return alert


def inventory_value_report(db: Session) -> schemas.InventoryValueReport:
    total_units = db.execute(select(func.coalesce(func.sum(models.Comic.quantity), 0))).scalar_one()
    total_value = db.execute(
        select(func.coalesce(func.sum(models.Comic.quantity * models.Comic.unit_price), 0.0))
    ).scalar_one()
    distinct_titles = db.execute(
        select(func.count(func.distinct(models.Comic.title)))
    ).scalar_one()
    return schemas.InventoryValueReport(
        total_units=int(total_units),
        total_value=float(total_value),
        distinct_titles=int(distinct_titles),
    )


def top_sellers_report(db: Session, *, limit: int = 10) -> schemas.TopSellersReport:
    stmt = (
        select(
            models.Comic.id.label("comic_id"),
            models.Comic.title,
            models.Comic.issue_number,
            func.coalesce(func.sum(models.Sale.quantity_sold), 0).label("total_sold"),
            func.coalesce(
                func.sum(models.Sale.quantity_sold * models.Sale.unit_price), 0.0
            ).label("revenue"),
        )
        .join(models.Sale, models.Sale.comic_id == models.Comic.id)
        .group_by(models.Comic.id)
        .order_by(func.sum(models.Sale.quantity_sold).desc())
        .limit(limit)
    )
    rows = db.execute(stmt).all()
    items = [
        schemas.TopSellerRow(
            comic_id=row.comic_id,
            title=row.title,
            issue_number=row.issue_number,
            total_sold=int(row.total_sold),
            revenue=float(row.revenue),
        )
        for row in rows
    ]
    return schemas.TopSellersReport(items=items)
