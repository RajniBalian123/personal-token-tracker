"""Local-only reporting: group buckets by repo, model, day, or month."""
from __future__ import annotations

import csv
import io
from collections import defaultdict

from .bucket import Bucket


def summarize(buckets: list[Bucket], by: str) -> list[dict]:
    groups: dict[str, dict] = defaultdict(
        lambda: {"calls": 0, "input": 0, "output": 0,
                 "cache_read": 0, "cost_usd": 0.0})
    for b in buckets:
        if by == "repo":
            key = b.repo
        elif by == "model":
            key = b.model
        elif by == "day":
            key = b.hour.strftime("%Y-%m-%d")
        elif by == "month":
            key = b.hour.strftime("%Y-%m")
        elif by == "branch":
            key = f"{b.repo}@{b.branch}" if b.branch else b.repo
        else:
            raise ValueError(f"unknown grouping: {by}")
        g = groups[key]
        g["calls"] += b.calls
        g["input"] += b.input_tokens
        g["output"] += b.output_tokens
        g["cache_read"] += b.cache_read_tokens
        g["cost_usd"] += b.cost_usd
    return [{"group": k, **v} for k, v in sorted(groups.items())]


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf, fieldnames=["group", "calls", "input", "output",
                         "cache_read", "cost_usd"])
    writer.writeheader()
    for row in rows:
        writer.writerow({**row, "cost_usd": f"{row['cost_usd']:.4f}"})
    return buf.getvalue()
