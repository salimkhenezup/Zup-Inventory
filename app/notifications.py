"""In-app notification helpers for low-stock alerts."""
from __future__ import annotations

from sqlalchemy.orm import Session

from . import models


def check_and_record_low_stock(db: Session, comic: models.Comic) -> models.Alert | None:
    """Create an alert if the comic just dropped below its reorder threshold.

    Only one unacknowledged alert is kept per comic at a time to avoid spam.
    Returns the newly created alert, or None if no alert was emitted.
    """
    if comic.quantity > comic.reorder_threshold:
        return None

    existing = (
        db.query(models.Alert)
        .filter(models.Alert.comic_id == comic.id, models.Alert.acknowledged.is_(False))
        .first()
    )
    if existing is not None:
        return None

    alert = models.Alert(
        comic_id=comic.id,
        message=(
            f"Low stock: {comic.title} #{comic.issue_number} is at {comic.quantity} "
            f"(reorder threshold: {comic.reorder_threshold})."
        ),
        quantity_at_alert=comic.quantity,
        threshold_at_alert=comic.reorder_threshold,
    )
    db.add(alert)
    db.flush()
    return alert
