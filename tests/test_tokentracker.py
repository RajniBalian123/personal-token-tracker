"""Checks for dedup, pricing math, bucketing, grace window, allowlist, watermark."""

import unittest
from datetime import datetime, timezone
from pathlib import Path

from src.bucket import Watermark, bucket_id, bucketize
from src.collect import collect, parse_jsonl
from src.pricing import load_prices, price_call
from src.report import summarize

ROOT = Path(__file__).resolve().parents[1]
PRICES = load_prices(ROOT / "data" / "prices.json")
REPO_MAP = {
    "/home/rajni/projects/kyc-compliance-rag": "rajnibalian123/kyc-compliance-rag",
    "/home/rajni/projects/knowledge-assistant-rag": "rajnibalian123/knowledge-assistant-rag",
}
EMAIL = "rajni.balian1@gmail.com"
NOW = datetime(2026, 11, 23, 0, 0, tzinfo=timezone.utc)


class TestCollect(unittest.TestCase):
    def test_duplicate_log_lines_count_once(self):
        calls = parse_jsonl(ROOT / "data" / "logs" / "claude-session-1.jsonl")
        self.assertEqual(len(calls), 6)  # 7 lines, msg_001 repeated

    def test_repo_allowlist(self):
        calls = collect(ROOT / "data" / "logs", REPO_MAP, set(REPO_MAP.values()))
        repos = {c.repo for c in calls}
        self.assertIn("rajnibalian123/kyc-compliance-rag", repos)
        self.assertIn("rajnibalian123/knowledge-assistant-rag", repos)
        self.assertNotIn("(other)", repos)

    def test_unknown_directory_is_other(self):
        calls = collect(ROOT / "data" / "logs", {}, set())
        self.assertTrue(all(c.repo == "(other)" for c in calls))
        self.assertTrue(all(c.branch == "" for c in calls))


class TestPricing(unittest.TestCase):
    def test_opus_long_context_tier(self):
        # msg_001: prompt 4,260,120 tokens crosses the 200k tier.
        # input 120 x $10/1M + output 31000 x $37.50/1M
        # + cache read 4,100,000 x $0.50/1M + cache write 160,000 x $6.25/1M
        calls = parse_jsonl(ROOT / "data" / "logs" / "claude-session-1.jsonl")
        call = next(c for c in calls if c.message_id == "msg_001")
        cost = price_call(call, PRICES)
        self.assertAlmostEqual(cost, 0.0012 + 1.1625 + 2.05 + 1.0, places=9)

    def test_unknown_model_has_no_price(self):
        calls = parse_jsonl(ROOT / "data" / "logs" / "claude-session-1.jsonl")
        call = calls[0]
        call.model = "no-such-model"
        self.assertIsNone(price_call(call, PRICES))


class TestBuckets(unittest.TestCase):
    def _priced_calls(self):
        calls = collect(ROOT / "data" / "logs", REPO_MAP, set(REPO_MAP.values()))
        for c in calls:
            c.cost = price_call(c, PRICES)
        return calls

    def test_bucket_id_is_deterministic(self):
        hour = datetime(2026, 11, 22, 14, 0, tzinfo=timezone.utc)
        a = bucket_id(EMAIL, "log.jsonl", "claude-opus-4-5", "repo", "main", hour)
        b = bucket_id(EMAIL, "log.jsonl", "claude-opus-4-5", "repo", "main", hour)
        c = bucket_id(EMAIL, "log.jsonl", "claude-opus-4-5", "repo", "main",
                      datetime(2026, 11, 22, 15, 0, tzinfo=timezone.utc))
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_incomplete_hour_is_excluded(self):
        calls = self._priced_calls()
        late = calls[0]
        late.ts = datetime(2026, 11, 22, 23, 58, tzinfo=timezone.utc)
        buckets = bucketize(calls, EMAIL, datetime(2026, 11, 23, 0, 0, tzinfo=timezone.utc))
        self.assertNotIn(datetime(2026, 11, 22, 23, 0, tzinfo=timezone.utc),
                         [b.hour for b in buckets])

    def test_watermark_sends_nothing_twice(self):
        calls = self._priced_calls()
        buckets = bucketize(calls, EMAIL, NOW)
        state = ROOT / "out" / "test-state.json"
        try:
            wm = Watermark(state)
            first = wm.new(buckets)
            self.assertEqual(len(first), len(buckets))
            wm.mark(first)
            wm2 = Watermark(state)
            self.assertEqual(wm2.new(buckets), [])
        finally:
            if state.exists():
                state.unlink()

    def test_report_totals_match_buckets(self):
        calls = self._priced_calls()
        buckets = bucketize(calls, EMAIL, NOW)
        rows = summarize(buckets, "repo")
        self.assertAlmostEqual(sum(r["cost_usd"] for r in rows),
                               sum(b.cost_usd for b in buckets), places=9)


if __name__ == "__main__":
    unittest.main()
