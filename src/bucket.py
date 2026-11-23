"""Hourly buckets: one per (identity, source, model, repo, branch, UTC hour).

The bucket ID is a SHA-256 of the key, so a re-send is dropped, never
double-counted. Only complete UTC hours are sent, with a 5-minute grace
period. A watermark file remembers every bucket already processed.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .collect import Call

GRACE = timedelta(minutes=5)


@dataclass
class Bucket:
    bucket_id: str
    hour: datetime
    email: str
    source: str
    tool: str
    model: str
    repo: str
    branch: str
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    unpriced_calls: int = 0


def bucket_id(email: str, source: str, model: str, repo: str,
              branch: str, hour: datetime) -> str:
    key = "|".join([email, source, model, repo, branch,
                    hour.strftime("%Y-%m-%dT%H:00:00Z")])
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return str(uuid.UUID(digest[:32]))


def hour_of(ts: datetime) -> datetime:
    return ts.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


def bucketize(calls: list[Call], email: str, now: datetime) -> list[Bucket]:
    """Group calls into hourly buckets, excluding hours that are not yet
    complete (hour end must be at least the grace period in the past)."""
    cutoff = now.astimezone(timezone.utc) - GRACE
    grouped: dict[tuple, Bucket] = {}
    for call in calls:
        hour = hour_of(call.ts)
        if hour + timedelta(hours=1) > cutoff:
            continue  # incomplete hour — wait for it to finish
        key = (call.source, call.model, call.repo, call.branch, hour)
        bucket = grouped.get(key)
        if bucket is None:
            bucket = Bucket(
                bucket_id=bucket_id(email, call.source, call.model,
                                    call.repo, call.branch, hour),
                hour=hour, email=email, source=call.source,
                tool=call.tool, model=call.model, repo=call.repo,
                branch=call.branch)
            grouped[key] = bucket
        bucket.calls += 1
        bucket.input_tokens += call.input_tokens
        bucket.output_tokens += call.output_tokens
        bucket.cache_read_tokens += call.cache_read
        bucket.cache_write_tokens += call.cache_write_5m + call.cache_write_1h
        if call.cost is None:
            bucket.unpriced_calls += 1
        else:
            bucket.cost_usd += call.cost
    return sorted(grouped.values(), key=lambda b: (b.hour, b.repo, b.model))


class Watermark:
    """Remembers processed bucket IDs so a re-run sends nothing twice."""

    def __init__(self, path: Path):
        self.path = path
        self.seen: set[str] = set()
        if path.exists():
            self.seen = set(json.loads(path.read_text(encoding="utf-8")))

    def new(self, buckets: list[Bucket]) -> list[Bucket]:
        return [b for b in buckets if b.bucket_id not in self.seen]

    def mark(self, buckets: list[Bucket]) -> None:
        self.seen.update(b.bucket_id for b in buckets)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(sorted(self.seen), indent=2),
                             encoding="utf-8")
