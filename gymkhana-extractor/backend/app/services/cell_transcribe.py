"""Cell/field-level transcription only. Never invents structure. Cache + spend limit."""
from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
from pathlib import Path

from openai import OpenAI
from pydantic import BaseModel, Field

from ..config import settings
from .cost import tokens_to_usd

SYSTEM = """You transcribe ONE image crop of handwriting or a stamp from a membership register.

ABSOLUTE RULES:
- Return only what is visibly written in THIS crop.
- Never invent amounts, dates, names, or member numbers.
- If blank / no ink: transcribed_value must be null, is_blank=true.
- If unreadable: transcribed_value null, is_unreadable=true.
- Preserve exact_visible_text as a literal description of marks (including uncertain glyphs as ?).
- Do not interpret arrows as payments or amounts.
- Do not infer missing digits.
"""


class CellTranscription(BaseModel):
    exact_visible_text: str | None = None
    transcribed_value: str | None = None
    uncertain_characters: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0, le=1)
    is_blank: bool = False
    is_unreadable: bool = False


def _client() -> OpenAI:
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY is not set")
    return OpenAI(api_key=settings.openai_api_key)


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


def image_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encode_crop(path: Path, max_edge: int = 512) -> tuple[str, str]:
    import cv2

    img = cv2.imread(str(path))
    if img is None:
        raise ValueError(f"bad crop {path}")
    h, w = img.shape[:2]
    scale = min(1.0, max_edge / max(h, w))
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)))
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise ValueError("encode failed")
    return base64.b64encode(buf.tobytes()).decode("ascii"), "image/jpeg"


class SpendGuard:
    def __init__(self, conn: sqlite3.Connection, limit_usd: float):
        self.conn = conn
        self.limit_usd = limit_usd

    def spent(self) -> float:
        row = self.conn.execute("SELECT COALESCE(SUM(cost_usd),0) s FROM transcription_cache").fetchone()
        return float(row["s"] if row["s"] is not None else 0)

    def check(self, est_add: float = 0.005) -> None:
        if self.spent() + est_add > self.limit_usd:
            raise RuntimeError(
                f"API spend limit reached: spent=${self.spent():.4f} limit=${self.limit_usd:.4f}"
            )


def get_cached(conn: sqlite3.Connection, digest: str, field_type: str) -> dict | None:
    row = conn.execute(
        "SELECT response_json FROM transcription_cache WHERE image_sha256=? AND field_type=?",
        (digest, field_type),
    ).fetchone()
    if not row:
        return None
    return json.loads(row["response_json"])


def put_cache(
    conn: sqlite3.Connection,
    digest: str,
    field_type: str,
    response: dict,
    cost_usd: float,
    model: str,
) -> None:
    conn.execute(
        """
        INSERT INTO transcription_cache (image_sha256, field_type, response_json, cost_usd, model, created_at)
        VALUES (?, ?, ?, ?, ?, datetime('now'))
        ON CONFLICT(image_sha256, field_type) DO UPDATE SET
          response_json=excluded.response_json,
          cost_usd=excluded.cost_usd,
          model=excluded.model
        """,
        (digest, field_type, json.dumps(response, ensure_ascii=False), cost_usd, model),
    )


def transcribe_crop(
    conn: sqlite3.Connection,
    crop_path: Path,
    field_type: str,
    *,
    spend_limit_usd: float,
    dry_run: bool = False,
) -> tuple[CellTranscription, dict]:
    digest = image_hash(crop_path)
    cached = get_cached(conn, digest, field_type)
    if cached:
        return CellTranscription.model_validate(cached["transcription"]), {
            "cached": True,
            "cost_usd": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "image_sha256": digest,
        }

    if dry_run:
        t = CellTranscription(
            exact_visible_text="[dry_run]",
            transcribed_value=None,
            is_blank=False,
            is_unreadable=True,
            confidence=0,
            uncertain_characters=["dry_run"],
        )
        return t, {"cached": False, "dry_run": True, "cost_usd": 0, "image_sha256": digest}

    guard = SpendGuard(conn, spend_limit_usd)
    guard.check()
    b64, mime = encode_crop(crop_path)
    client = _client()
    schema = _strict_schema(CellTranscription.model_json_schema())
    hint = {
        "member_no": "Transcribe digits in the red M.No. stamp/box only.",
        "name": "Transcribe the member name from the sticker/label only.",
        "phone": "Transcribe phone number digits only.",
        "cell": "Transcribe any amount/date marks in this single grid cell. Blank → is_blank.",
    }.get(field_type, "Transcribe visible handwriting only.")

    resp = client.chat.completions.create(
        model=settings.openai_vision_model,
        temperature=0,
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "cell_transcription", "strict": True, "schema": schema},
        },
        messages=[
            {"role": "system", "content": SYSTEM},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": hint},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}", "detail": "high"},
                    },
                ],
            },
        ],
    )
    data = json.loads(resp.choices[0].message.content or "{}")
    transcription = CellTranscription.model_validate(data)
    usage = resp.usage
    pt = int(getattr(usage, "prompt_tokens", 0) or 0)
    ct = int(getattr(usage, "completion_tokens", 0) or 0)
    cost = tokens_to_usd(pt, ct)
    put_cache(
        conn,
        digest,
        field_type,
        {"transcription": transcription.model_dump()},
        cost,
        settings.openai_vision_model,
    )
    return transcription, {
        "cached": False,
        "cost_usd": cost,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "image_sha256": digest,
    }
