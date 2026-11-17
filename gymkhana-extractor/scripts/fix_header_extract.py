"""One-off: split page 2, crop headers, extract member identity."""
from __future__ import annotations

import base64
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from openai import OpenAI
from PIL import Image

from app.config import settings
from app.models import MemberExtraction


def b64_jpeg(img: Image.Image, max_edge: int = 1600) -> str:
    img = img.convert("RGB")
    w, h = img.size
    scale = min(1.0, max_edge / max(w, h))
    if scale < 1.0:
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def main() -> None:
    path = ROOT / "output/pages/preprocessed/page_0002.png"
    if not path.exists():
        path = ROOT / "output/pages/preprocessed/page_0002.jpg"
    img = Image.open(path).convert("RGB")
    w, h = img.size
    mid = w // 2
    halves = [img.crop((0, 0, mid, h)), img.crop((mid, 0, w, h))]
    client = OpenAI(api_key=settings.openai_api_key)
    schema = MemberExtraction.model_json_schema()

    def strict(node):
        if not isinstance(node, dict):
            return node
        out = dict(node)
        if out.get("type") == "object" or "properties" in out:
            out["additionalProperties"] = False
            out["properties"] = {k: strict(v) for k, v in (out.get("properties") or {}).items()}
            out["required"] = list(out["properties"].keys())
        if "items" in out and isinstance(out["items"], dict):
            out["items"] = strict(out["items"])
        if "$defs" in out:
            out["$defs"] = {k: strict(v) for k, v in out["$defs"].items()}
        if "anyOf" in out:
            out["anyOf"] = [strict(v) if isinstance(v, dict) else v for v in out["anyOf"]]
        out.pop("title", None)
        out.pop("default", None)
        return out

    for i, half in enumerate(halves):
        hw, hh = half.size
        header = half.crop((0, 0, hw, int(hh * 0.42)))
        # save debug
        out = ROOT / "output/pages/preprocessed" / f"page_0002_header_{i}.jpg"
        header.convert("RGB").save(out, quality=92)
        print("saved", out)
        b64 = b64_jpeg(header, 1600)
        resp = client.chat.completions.create(
            model=settings.openai_vision_model,
            temperature=0,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "member",
                    "strict": True,
                    "schema": strict(schema),
                },
            },
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Read the membership HEADER sticker only. "
                        "Transcribe full_name letter-by-letter from the purple/white label. "
                        "member_no from red M.No. box. "
                        "mobile = 10-digit phone starting 6-9; landline = shorter. "
                        "No payment amounts on header — year_entries=[]. "
                        "If you see May/December + year near arrows in the visible strip, set membership_start_*."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Transcribe this member header exactly."},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}", "detail": "high"}},
                    ],
                },
            ],
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        print(f"HALF {i}", json.dumps(data, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
