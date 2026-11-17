from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class YearColumnEntry(BaseModel):
    """One printed year column on the Memorandum of Receipts grid."""

    column_year: int | None = None
    due_month: int | None = Field(default=None, ge=1, le=12)
    amount: float | None = None
    paid: bool = False
    payment_date: str | None = None
    notes: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain: bool = False


class MemberExtraction(BaseModel):
    """One physical register card / member sheet."""

    member_no: str | None = None
    full_name: str | None = None
    address: str | None = None
    landline: str | None = None
    mobile: str | None = None
    membership_start_month: int | None = Field(default=None, ge=1, le=12)
    membership_start_year: int | None = None
    due_month: int | None = Field(default=None, ge=1, le=12)
    next_due_year: int | None = None
    handwritten_notes: str | None = None
    year_entries: list[YearColumnEntry] = Field(default_factory=list)
    overall_confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain_fields: list[str] = Field(default_factory=list)
    needs_review: bool = True


class PageExtraction(BaseModel):
    """One photographed PDF page — may contain 1 or 2 member cards."""

    members: list[MemberExtraction] = Field(default_factory=list)
    page_notes: str | None = None
    overall_confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain_fields: list[str] = Field(default_factory=list)
    needs_review: bool = True


class CostEstimate(BaseModel):
    pages: int
    model: str
    detail: str
    est_input_tokens: int
    est_output_tokens: int
    est_usd: float
    notes: str


class JobCreate(BaseModel):
    name: str = "job"
    mode: Literal["preprocess", "extract", "full"] = "full"
    start_page: int = 1
    end_page: int | None = None
    dry_run: bool = False
    force: bool = False


class ReviewDecision(BaseModel):
    action: Literal["approve", "reject", "save"]
    corrected: dict[str, Any] | None = None
    reviewer_note: str | None = None
