"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ComicBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    issue_number: str = Field(..., min_length=1, max_length=64)
    quantity: int = Field(0, ge=0)
    reorder_threshold: int = Field(0, ge=0)
    unit_price: float = Field(0.0, ge=0)


class ComicCreate(ComicBase):
    pass


class ComicUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=255)
    issue_number: str | None = Field(None, min_length=1, max_length=64)
    quantity: int | None = Field(None, ge=0)
    reorder_threshold: int | None = Field(None, ge=0)
    unit_price: float | None = Field(None, ge=0)


class ComicOut(ComicBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    updated_at: datetime
    below_threshold: bool = False


class QuantityAdjust(BaseModel):
    delta: int = Field(..., description="Positive to add stock, negative to remove")


class SaleCreate(BaseModel):
    quantity_sold: int = Field(..., gt=0)
    unit_price: float | None = Field(None, ge=0)


class SaleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    comic_id: int
    quantity_sold: int
    unit_price: float
    sold_at: datetime


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    comic_id: int
    message: str
    quantity_at_alert: int
    threshold_at_alert: int
    acknowledged: bool
    created_at: datetime


class InventoryValueReport(BaseModel):
    total_units: int
    total_value: float
    distinct_titles: int


class TopSellerRow(BaseModel):
    comic_id: int
    title: str
    issue_number: str
    total_sold: int
    revenue: float


class TopSellersReport(BaseModel):
    items: list[TopSellerRow]
