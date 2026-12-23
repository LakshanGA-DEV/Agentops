"""Cost estimates from versioned price tables. No price means no estimate; a missing price is never treated as zero."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import PriceVersion

# Fictional prices so the demo can show cost analytics. They belong to no real model.
SYNTHETIC_PRICES: list[dict[str, Any]] = [
    {
        "provider": "synthetic",
        "model": model,
        "input_per_million": inp,
        "output_per_million": out,
        "source": "Fictional demo price",
        "synthetic": True,
    }
    for model, inp, out in (("sim-atlas", 3.0, 15.0), ("sim-comet", 0.8, 4.0), ("sim-ember", 0.1, 0.4))
]


def current_prices(db: Session, project_id: str) -> PriceVersion | None:
    return db.scalar(
        select(PriceVersion).where(PriceVersion.project_id == project_id).order_by(PriceVersion.number.desc()).limit(1)
    )


def find_price(prices: PriceVersion | None, provider: str, *models: str) -> dict[str, Any] | None:
    if prices is None:
        return None
    for model in models:
        for entry in prices.entries:
            if entry["provider"] == provider and entry["model"] == model:
                return entry
    return None


def estimate_cost(
    price: dict[str, Any] | None, input_tokens: int | None, output_tokens: int | None, cached_tokens: int | None = None
) -> float | None:
    """Cached tokens are part of the input count. Without a cached rate they are charged at the full rate."""
    if price is None or input_tokens is None or output_tokens is None:
        return None
    rate = price["input_per_million"]
    cached = min(cached_tokens or 0, input_tokens)
    cached_rate = price.get("cached_input_per_million")
    cached_rate = rate if cached_rate is None else cached_rate
    total = (input_tokens - cached) * rate + cached * cached_rate + output_tokens * price["output_per_million"]
    return total / 1_000_000
