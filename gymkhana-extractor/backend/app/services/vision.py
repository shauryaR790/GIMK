from __future__ import annotations

import base64
import io
import json
from pathlib import Path

from openai import OpenAI
from PIL import Image

from ..config import settings
from ..models import MemberExtraction, PageExtraction
from .cost import tokens_to_usd

SYSTEM_PROMPT_MULTI = """You read photographed Gandhinagar Gymkhana membership register pages.

CRITICAL — MULTIPLE CARDS
- One photo often contains TWO physical register cards (left/right or top/bottom).
- Count every distinct red/printed M.No. box. Return ONE object in members[] per card.
- Never merge two cards. Never skip a card. Never copy name/phone/grid from one card onto another.

HEADER (per card)
- member_no: exact digits from that card's M.No. box (keep leading zeros)
- full_name / address: ONLY from that card's purple/white sticker text
- Phones by shape: 10-digit starting 6-9 = mobile; shorter/0/232/079 = landline

AMOUNTS — STRICT
- amount ONLY if a clear rupee figure is written (600, 600/-, Rs.600).
- No written amount → amount=null, paid=false. NEVER invent 600.
- Notes like "May 2015" / "December 2011" are start/due hints, NOT payments.

ARROW / DUE / START
- Arrow-end month = due_month. Start year/month from handwritten year near arrow if present.
- year_entries only for columns with a real mark; empty 2024-2028 grid → year_entries=[] or unpaid null amounts only if an arrow exists in that column.

RULES: never invent; use null; flag uncertain_fields when unsure.
"""

SYSTEM_PROMPT_SINGLE = """You read ONE Gandhinagar Gymkhana membership register card (cropped so only one M.No. is present).

HEADER
- member_no from the red M.No. box (keep leading zeros, e.g. 002)
- full_name and address from the sticker on THIS card only — read letter by letter; do not guess
- If the name is unreadable, full_name=null and add "full_name" to uncertain_fields, needs_review=true
- Phones by shape: 10-digit starting 6-9 = mobile; shorter/0/232/079 = landline

AMOUNTS — ZERO TOLERANCE FOR INVENTION
- amount ONLY if you can see an explicit rupee figure written in the grid (600, 600/-, Rs.600, etc.)
- If the 2024–2028 grid cells are blank → year_entries MUST be []
- NEVER invent 600. NEVER copy amounts from memory or other cards.
- "May 2015" / "December 2011" / arrows alone are NOT payments and NOT amounts.

ARROW / DUE / START
- Arrow end = due_month when visible.
- Handwritten year near arrow = membership_start_year when clear.
- Prefer empty year_entries over fake paid rows.

RULES: never invent; use null; needs_review if unsure about the name.
"""

USER_PROMPT_MULTI = """Extract EVERY membership card in this photo into members[]. Two cards ⇒ two members. Empty grids ⇒ empty year_entries. Do not invent amounts."""

USER_PROMPT_SINGLE = """Extract this single membership card.
Read member_no and sticker name exactly.
If payment grid has no rupee figures, return year_entries=[].
Do not invent amounts. Do not invent names."""

def _client() -> OpenAI:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not set. Add it to .env before extraction.")
    return OpenAI(api_key=settings.openai_api_key)


def _pil_to_b64(img: Image.Image, *, max_edge: int) -> tuple[str, str]:
    img = img.convert("RGB")
    w, h = img.size
    scale = min(1.0, max_edge / max(w, h))
    if scale < 1.0:
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii"), "image/jpeg"


def _upright_card(crop: Image.Image) -> Image.Image:
    """Ensure member header/sticker is near the top (not upside-down)."""
    rgb = crop.convert("RGB")
    w, h = rgb.size
    top = rgb.crop((0, 0, w, max(1, h // 3)))
    bottom = rgb.crop((0, h - max(1, h // 3), w, h))

    def sticker_score(piece: Image.Image) -> float:
        # Purple/pink stickers + red M.No ink concentrate near the header
        px = list(piece.resize((64, 64)).getdata())
        score = 0.0
        for r, g, b in px:
            if r > 90 and b > 90 and g < r - 15 and g < b - 5:
                score += 2.0  # purple-ish
            if r > 140 and g < 90 and b < 90:
                score += 1.5  # red stamp
            if r < 80 and g < 80 and b < 80:
                score += 0.05  # printed text
        return score

    if sticker_score(bottom) > sticker_score(top) * 1.05:
        return rgb.transpose(Image.Transpose.ROTATE_180)
    return rgb


def _split_dual_crops(img: Image.Image) -> list[Image.Image]:
    """Split open-book spreads into two upright card crops."""
    w, h = img.size
    overlap = int(0.02 * min(w, h))
    crops: list[Image.Image]
    if w >= h * 1.15:
        mid = w // 2
        crops = [
            img.crop((0, 0, mid + overlap, h)),
            img.crop((mid - overlap, 0, w, h)),
        ]
    elif h >= w * 1.25:
        mid = h // 2
        crops = [
            img.crop((0, 0, w, mid + overlap)),
            img.crop((0, mid - overlap, w, h)),
        ]
    else:
        crops = [img]
    return [_upright_card(c) for c in crops]


def _call_structured(
    *,
    system: str,
    user: str,
    b64: str,
    mime: str,
    schema_model: type,
) -> tuple[dict, dict]:
    client = _client()
    schema = schema_model.model_json_schema()
    response = client.chat.completions.create(
        model=settings.openai_vision_model,
        temperature=0,
        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": schema_model.__name__.lower(),
                "strict": True,
                "schema": _strict_schema(schema),
            },
        },
        messages=[
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime};base64,{b64}",
                            "detail": settings.openai_image_detail,
                        },
                    },
                ],
            },
        ],
    )
    content = response.choices[0].message.content or "{}"
    data = json.loads(content)
    usage = response.usage
    meta = {
        "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
        "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
    }
    return data, meta


def extract_page(image_path: Path, *, dry_run: bool = False) -> tuple[PageExtraction, dict]:
    if dry_run:
        payload = PageExtraction(
            needs_review=True,
            uncertain_fields=["dry_run"],
            overall_confidence=0,
            page_notes="Dry run — no OpenAI call made.",
            members=[],
        )
        return payload, {"dry_run": True, "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0}

    img = Image.open(image_path).convert("RGB")
    w, h = img.size
    is_spread = w >= h * 1.15 or h >= w * 1.35

    prompt_tokens = 0
    completion_tokens = 0
    members: list[MemberExtraction] = []

    if is_spread:
        crops = _split_dual_crops(img)
        for crop in crops:
            b64, mime = _pil_to_b64(crop, max_edge=max(settings.vision_max_edge, 1800))
            data, meta = _call_structured(
                system=SYSTEM_PROMPT_SINGLE,
                user=USER_PROMPT_SINGLE,
                b64=b64,
                mime=mime,
                schema_model=MemberExtraction,
            )
            prompt_tokens += meta["prompt_tokens"]
            completion_tokens += meta["completion_tokens"]
            members.append(MemberExtraction.model_validate(data))
        # De-dupe if split accidentally duplicated the same M.No.
        seen: set[str] = set()
        unique: list[MemberExtraction] = []
        for m in members:
            key = (m.member_no or "").strip()
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            unique.append(m)
        members = unique
        extraction = PageExtraction(
            members=members,
            page_notes=f"split_extract crops={len(crops)}",
            overall_confidence=min((m.overall_confidence or 0) for m in members) if members else 0,
            uncertain_fields=[f for m in members for f in m.uncertain_fields],
            needs_review=any(m.needs_review or m.uncertain_fields for m in members) or len(members) < 2,
        )
    else:
        b64, mime = _pil_to_b64(img, max_edge=settings.vision_max_edge)
        data, meta = _call_structured(
            system=SYSTEM_PROMPT_MULTI,
            user=USER_PROMPT_MULTI,
            b64=b64,
            mime=mime,
            schema_model=PageExtraction,
        )
        prompt_tokens += meta["prompt_tokens"]
        completion_tokens += meta["completion_tokens"]
        if "members" not in data and ("member_no" in data or "full_name" in data):
            data = {
                "members": [data],
                "page_notes": data.get("page_notes"),
                "overall_confidence": data.get("overall_confidence"),
                "uncertain_fields": data.get("uncertain_fields") or [],
                "needs_review": bool(data.get("needs_review", True)),
            }
        extraction = PageExtraction.model_validate(data)

    cost_meta = {
        "model": settings.openai_vision_model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_usd": tokens_to_usd(prompt_tokens, completion_tokens),
        "raw": extraction.model_dump(),
    }
    return extraction, cost_meta


def _strict_schema(schema: dict) -> dict:
    def walk(node: dict) -> dict:
        if not isinstance(node, dict):
            return node
        out = dict(node)
        if out.get("type") == "object" or "properties" in out:
            out["additionalProperties"] = False
            props = out.get("properties") or {}
            out["properties"] = {k: walk(v) for k, v in props.items()}
            out["required"] = list(out["properties"].keys())
        if "items" in out and isinstance(out["items"], dict):
            out["items"] = walk(out["items"])
        if "$defs" in out:
            out["$defs"] = {k: walk(v) for k, v in out["$defs"].items()}
        if "anyOf" in out:
            out["anyOf"] = [walk(v) if isinstance(v, dict) else v for v in out["anyOf"]]
        out.pop("title", None)
        out.pop("default", None)
        return out

    return walk(schema)
