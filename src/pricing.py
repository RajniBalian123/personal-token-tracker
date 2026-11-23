"""Price one call at API list rates.

Mirrors the tokscan pricing rules: cache read/write priced separately, and a
long-context tier applies when the prompt crosses a threshold. Returns None
when the model has no price entry — unknown is better than wrong.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .collect import Call

TIER_RE = re.compile(r"^input_cost_per_token_above_(\d+)k_tokens$")


def load_prices(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def find_price(prices: dict, model: str) -> dict | None:
    if not model:
        return None
    entry = prices.get(model)
    if entry and entry.get("input_cost_per_token") is not None:
        return entry
    return None


def price_call(call: Call, prices: dict) -> float | None:
    if call.cost is not None:
        return call.cost
    entry = find_price(prices, call.model)
    if entry is None:
        return None
    prompt = (call.input_tokens + call.cache_read
              + call.cache_write_5m + call.cache_write_1h)
    tier = 0
    for key in entry:
        m = TIER_RE.match(key)
        if m and prompt > int(m.group(1)) * 1000 and int(m.group(1)) > tier:
            tier = int(m.group(1))
    suffix = f"_above_{tier}k_tokens" if tier else ""

    def rate(name: str) -> float | None:
        if suffix and entry.get(name + suffix) is not None:
            return entry[name + suffix]
        return entry.get(name)

    inp = rate("input_cost_per_token") or 0.0
    out = rate("output_cost_per_token") or 0.0
    cache_read = rate("cache_read_input_token_cost")
    if cache_read is None:
        cache_read = inp * 0.1
    cache_write = rate("cache_creation_input_token_cost")
    if cache_write is None:
        cache_write = inp * 1.25
    cache_write_1h = entry.get("cache_creation_input_token_cost_above_1hr")
    if cache_write_1h is None:
        cache_write_1h = inp * 2
    return (call.input_tokens * inp
            + call.output_tokens * out
            + call.cache_read * cache_read
            + call.cache_write_5m * cache_write
            + call.cache_write_1h * cache_write_1h)
