"""Payment-only Vision: roster supplies identity; API only reads M.No + payment grid."""
from __future__ import annotations

import base64
import json
import re

import cv2
from openai import OpenAI
from pydantic import BaseModel, Field

from ..config import settings
from . import cv_layout
from .cost import tokens_to_usd

MNO_SYSTEM = """Read M.No AND the member's personal name from the card header.

1) member_no: digits from red M.No stamp or sticky note (1-4 digits, e.g. 001, 007, 482).
2) member_name: the PERSON's name on the sticky note / name label (e.g. V.K.Cheba, Shri Raval Yogeshkumar).
   Prefer the handwritten/sticker person name. Do NOT return bank/company titles like
   "The Manager State Bank Of India" unless no person name is visible.
Ignore phone, address, amounts, years. Unreadable → null. Never invent."""

GRID_SYSTEM = """Extract payment marks from a Gandhinagar Gymkhana Memorandum of Receipts grid.

RULES — FINANCIAL, NO INVENTION:
- paid=true ONLY when a clear rupee amount is written in that year column (e.g. 600, 600/-).
- If a year column has no amount → paid=false, amount=null.
- Arrows alone are NOT payments.
- A handwritten year like 2016 / 2018 beside an arrow is start_year_note (membership began), NOT a payment.

CRITICAL MONTH RULES:
- due_month = month row (1-12) where the coverage ARROW ENDS / points. That is when membership is due.
- paid_month (on each paid year) = month row where the amount/date is WRITTEN in the box. That is when they paid.
- These can differ. Do NOT set due_month from the filled amount box unless the arrow also ends there.
- Membership lasts ONE year: if due is December, next due is next December.

Do NOT extract name, address, phone, or member_no.
Unreadable → null. Never guess amounts or dates.
"""


class PayEntry(BaseModel):
    year: int | None = None
    amount: float | None = None
    paid: bool = False
    payment_date: str | None = None
    paid_month: int | None = Field(default=None, ge=1, le=12)
    due_month: int | None = Field(default=None, ge=1, le=12)  # legacy; prefer paid_month


class MnoOnlyResult(BaseModel):
    member_no: str | None = None
    member_name: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain: bool = False


class GridOnlyResult(BaseModel):
    due_month: int | None = Field(default=None, ge=1, le=12)
    start_year_note: int | None = None
    payments: list[PayEntry] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain: bool = False


class PaymentCardResult(BaseModel):
    member_no: str | None = None
    member_name: str | None = None
    due_month: int | None = Field(default=None, ge=1, le=12)
    start_year_note: int | None = None
    payments: list[PayEntry] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0, le=1)
    uncertain: bool = False


def _client() -> OpenAI:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY missing")
    return OpenAI(api_key=settings.openai_api_key)


def _strict(schema: dict) -> dict:
    def walk(n: dict) -> dict:
        if not isinstance(n, dict):
            return n
        o = dict(n)
        if o.get("type") == "object" or "properties" in o:
            o["additionalProperties"] = False
            props = o.get("properties") or {}
            o["properties"] = {k: walk(v) for k, v in props.items()}
            o["required"] = list(o["properties"].keys())
        if "items" in o and isinstance(o["items"], dict):
            o["items"] = walk(o["items"])
        if "$defs" in o:
            o["$defs"] = {k: walk(v) for k, v in o["$defs"].items()}
        if "anyOf" in o:
            o["anyOf"] = [walk(v) if isinstance(v, dict) else v for v in o["anyOf"]]
        o.pop("title", None)
        o.pop("default", None)
        return o

    return walk(schema)


def _b64(img, max_edge: int = 900) -> str:
    h, w = img.shape[:2]
    scale = min(1.0, max_edge / max(h, w))
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)))
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("encode failed")
    return base64.b64encode(buf.tobytes()).decode("ascii")


def _upscale_mno(img):
    """Make stamp digits large enough for Vision."""
    h, w = img.shape[:2]
    target = 480
    scale = max(3.0, target / max(h, w))
    return cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC)


def normalize_member_no(raw: str | None) -> str | None:
    if not raw:
        return None
    digits = "".join(ch for ch in str(raw) if ch.isdigit())
    if not digits:
        return None
    # Roster max is 1466 — reject phone-like / garbage
    if len(digits) > 4:
        return None
    value = int(digits)
    if value < 1 or value > 2000:
        return None
    return digits.zfill(3) if len(digits) <= 3 else digits


def prepare_card_crops(card_bgr) -> tuple[object, object, object]:
    """Return (mno_header_band, grid_crop, layout_meta)."""
    upright = cv_layout.upright_card_for_grid(card_bgr)
    grid, row_ys, col_xs, years, months = cv_layout.detect_grid(upright)
    # Full header band — sticky-note M.Nos + red stamps (red-only crop was failing)
    mno_img = cv_layout.header_mno_band(upright)
    if grid is not None:
        g = grid
        pad = 8
        grid_box = cv_layout.BBox(
            max(0, g.x - pad),
            max(0, g.y - int(g.h * 0.12)),
            min(upright.shape[1] - max(0, g.x - pad), g.w + 2 * pad),
            min(upright.shape[0] - max(0, g.y - int(g.h * 0.12)), int(g.h * 1.15)),
        )
        grid_img = cv_layout.crop_box(upright, grid_box)
    else:
        h, w = upright.shape[:2]
        grid_img = upright[int(h * 0.32) : h, 0:w].copy()
    meta = {"years": years, "months": months, "has_grid": grid is not None}
    return mno_img, grid_img, meta


def _scrub_payments(payments: list[PayEntry], due_month: int | None) -> list[PayEntry]:
    cleaned: list[PayEntry] = []
    for p in payments:
        amount = p.amount if p.amount is not None and p.amount > 0 else None
        paid = bool(p.paid) and amount is not None
        if not paid:
            amount = None
        paid_month = p.paid_month or p.due_month  # filled box month
        cleaned.append(
            PayEntry(
                year=p.year,
                amount=amount,
                paid=paid,
                payment_date=p.payment_date if paid else None,
                paid_month=paid_month if paid else None,
                due_month=due_month,  # arrow-end due (card-level)
            )
        )
    return cleaned


def read_member_no(mno_img, *, client: OpenAI | None = None) -> tuple[str | None, str | None, dict]:
    client = client or _client()
    # Header band is already wide; mild upscale only if tiny
    h, w = mno_img.shape[:2]
    if max(h, w) < 700:
        mno_img = _upscale_mno(mno_img)
    schema = _strict(MnoOnlyResult.model_json_schema())
    resp = client.chat.completions.create(
        model=settings.openai_vision_model,
        temperature=0,
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "mno_only", "strict": True, "schema": schema},
        },
        messages=[
            {"role": "system", "content": MNO_SYSTEM},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Read M.No digits AND the person's name from sticky note/label.",
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{_b64(mno_img, 900)}",
                            "detail": "high",
                        },
                    },
                ],
            },
        ],
    )
    data = json.loads(resp.choices[0].message.content or "{}")
    parsed = MnoOnlyResult.model_validate(data)
    usage = resp.usage
    pt = int(getattr(usage, "prompt_tokens", 0) or 0)
    ct = int(getattr(usage, "completion_tokens", 0) or 0)
    name = (parsed.member_name or "").strip() or None
    return normalize_member_no(parsed.member_no), name, {
        "cost_usd": tokens_to_usd(pt, ct),
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "raw_mno": parsed.member_no,
        "member_name": name,
        "mno_confidence": parsed.confidence,
        "mno_uncertain": parsed.uncertain,
    }


def read_payment_grid(
    grid_img,
    *,
    years_hint: list | None = None,
    client: OpenAI | None = None,
) -> tuple[GridOnlyResult, dict]:
    client = client or _client()
    schema = _strict(GridOnlyResult.model_json_schema())
    resp = client.chat.completions.create(
        model=settings.openai_vision_model,
        temperature=0,
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "payment_grid", "strict": True, "schema": schema},
        },
        messages=[
            {"role": "system", "content": GRID_SYSTEM},
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "Payment grid only. Empty amount ⇒ unpaid. "
                            "due_month = arrow END month. paid_month = month box where amount is written. "
                            f"Printed year headers may be {years_hint or '2024-2028'}."
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{_b64(grid_img, 1000)}",
                            "detail": "low",
                        },
                    },
                ],
            },
        ],
    )
    data = json.loads(resp.choices[0].message.content or "{}")
    grid = GridOnlyResult.model_validate(data)
    grid.payments = _scrub_payments(grid.payments, grid.due_month)
    usage = resp.usage
    pt = int(getattr(usage, "prompt_tokens", 0) or 0)
    ct = int(getattr(usage, "completion_tokens", 0) or 0)
    return grid, {
        "cost_usd": tokens_to_usd(pt, ct),
        "prompt_tokens": pt,
        "completion_tokens": ct,
    }


def _resolve_roster(mno: str | None, roster_nos: set[str] | None) -> tuple[str | None, bool]:
    """Return (canonical_roster_no, off_roster)."""
    if not mno:
        return None, False
    if roster_nos is None:
        return mno, False
    if mno in roster_nos:
        return mno, False
    as_int = int(re.sub(r"\D", "", mno) or 0)
    for cand in roster_nos:
        if int(re.sub(r"\D", "", cand) or 0) == as_int:
            return cand, False
    return mno, True


def extract_payments_from_card(
    card_bgr,
    *,
    dry_run: bool = False,
    skip_grid_if_mno: set[str] | None = None,
    roster_nos: set[str] | None = None,
) -> tuple[PaymentCardResult, dict]:
    """
    Two-step cheap extract:
    1) high-detail header M.No
    2) low-detail grid only if M.No is on roster and not already scanned
    """
    if dry_run:
        return PaymentCardResult(uncertain=True, confidence=0), {
            "dry_run": True,
            "cost_usd": 0,
        }

    client = _client()
    cost = 0.0
    out_meta: dict = {"grid_skipped": False}
    mno = None
    member_name: str | None = None
    grid_img = None
    meta: dict = {}

    # 1) normal upright  2) forced opposite portrait if M.No fails
    upright = cv_layout.upright_card_for_grid(card_bgr)
    forced_alt = cv2.rotate(upright, cv2.ROTATE_180)
    attempt_cards = [upright, forced_alt]

    for attempt_i, attempt_card in enumerate(attempt_cards):
        mno_img = cv_layout.header_mno_band(attempt_card)
        grid, row_ys, col_xs, years, months = cv_layout.detect_grid(attempt_card)
        if grid is not None:
            g = grid
            pad = 8
            grid_box = cv_layout.BBox(
                max(0, g.x - pad),
                max(0, g.y - int(g.h * 0.12)),
                min(attempt_card.shape[1] - max(0, g.x - pad), g.w + 2 * pad),
                min(attempt_card.shape[0] - max(0, g.y - int(g.h * 0.12)), int(g.h * 1.15)),
            )
            grid_img = cv_layout.crop_box(attempt_card, grid_box)
        else:
            h, w = attempt_card.shape[:2]
            grid_img = attempt_card[int(h * 0.32) : h, 0:w].copy()
        meta = {"years": years, "months": months, "has_grid": grid is not None}

        cand, name, mno_meta = read_member_no(mno_img, client=client)
        cost = round(cost + float(mno_meta.get("cost_usd") or 0), 6)
        out_meta.update(mno_meta)
        out_meta["mno_attempt"] = attempt_i
        resolved, off = _resolve_roster(cand, roster_nos)
        if resolved and not off:
            mno = resolved
            member_name = name
            break
        if cand and off:
            out_meta["last_off_roster"] = cand
            continue
    out_meta["cost_usd"] = cost
    out_meta.update(meta)

    if not mno:
        if out_meta.get("last_off_roster"):
            out_meta["off_roster"] = True
            return PaymentCardResult(member_no=out_meta["last_off_roster"], uncertain=True), out_meta
        return PaymentCardResult(member_no=None, uncertain=True), out_meta

    if skip_grid_if_mno is not None and mno in skip_grid_if_mno:
        out_meta["grid_skipped"] = True
        out_meta["already_scanned"] = True
        return PaymentCardResult(member_no=mno, member_name=member_name), out_meta

    assert grid_img is not None
    grid, grid_meta = read_payment_grid(grid_img, years_hint=meta.get("years"), client=client)
    cost = round(cost + float(grid_meta.get("cost_usd") or 0), 6)
    out_meta.update(grid_meta)
    out_meta["cost_usd"] = cost
    return (
        PaymentCardResult(
            member_no=mno,
            member_name=member_name,
            due_month=grid.due_month,
            start_year_note=grid.start_year_note,
            payments=grid.payments,
            confidence=grid.confidence,
            uncertain=grid.uncertain,
        ),
        out_meta,
    )
