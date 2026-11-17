from __future__ import annotations

from ..config import settings
from ..models import CostEstimate


def estimate_cost(pages: int) -> CostEstimate:
    detail = settings.openai_image_detail.lower()
    image_tokens = settings.est_image_tokens_high if detail == "high" else settings.est_image_tokens_low
    # Prompt + schema text ~700 tokens
    prompt_tokens = 700
    input_tokens = pages * (image_tokens + prompt_tokens)
    output_tokens = pages * settings.est_output_tokens_per_page
    usd = (input_tokens / 1_000_000) * settings.est_input_usd_per_1m + (
        output_tokens / 1_000_000
    ) * settings.est_output_usd_per_1m
    return CostEstimate(
        pages=pages,
        model=settings.openai_vision_model,
        detail=detail,
        est_input_tokens=input_tokens,
        est_output_tokens=output_tokens,
        est_usd=round(usd, 2),
        notes=(
            "Estimate only. Uses configured EST_* rates and resized Vision images. "
            "Original PDF/images stay local. No API call is made by this estimate."
        ),
    )


def tokens_to_usd(prompt_tokens: int, completion_tokens: int) -> float:
    return round(
        (prompt_tokens / 1_000_000) * settings.est_input_usd_per_1m
        + (completion_tokens / 1_000_000) * settings.est_output_usd_per_1m,
        6,
    )
