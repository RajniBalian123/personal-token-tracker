# Personal Token Tracker

How I count tokens for my personal projects — a working demo of the pattern
behind tokscan: coding agents already write token counts to local log files,
so you can measure usage and API-equivalent cost without API keys, proxies,
or changing how you work.

This is a personal demo project, rebuilt from scratch with synthetic data. It
captures the mechanism — collect, dedupe, price, bucket, report — without any
client code or real usage data.

## The problem

I run several personal projects through coding agents, and I want to know
where the tokens go: which project, which model, what it would cost at API
rates. Subscriptions don't itemize by project, and guessing is not a budget.
The answer is already on disk — the agents log every call.

## How it works

```
Agent session logs (JSONL, one line per content block)
  -> collect: one row per message + request ID (dedupe repeated usage lines)
  -> price: API list rates per model, incl. cache read/write + long-context tiers
  -> bucket: one hourly bucket per (email, source log, model, repo, branch, UTC hour)
  -> deterministic bucket ID (SHA-256 of the bucket key — a re-send is dropped, never double-counted)
  -> only complete UTC hours, 5-minute grace (data lags up to ~1h20m)
  -> report: by repo, model, day, month — local only, sends nothing
```

## Run it

```bash
python -m src.run_demo
```

Pure standard library, no dependencies. It reads the synthetic session logs
in `data/logs/`, prices every call, buckets the completed hours, and prints
the report — plus a CSV under `out/`. Run it twice: the second run sends
nothing new, because the watermark remembers every bucket already processed.

Run the checks:

```bash
python -m unittest discover -s tests -v
```

## The numbers

- **Dollars are API-equivalent, not real spend.** Each call is priced at list
  rates (see `data/prices.json`). Subscriptions cost less, so to cost a
  project, take its share of total API-equivalent dollars and apply it to the
  real subscription bill.
- **Cache dominates.** Most input tokens arrive through cache reads, which
  cost a tenth of fresh input. A report that ignores cache pricing overstates
  cost by an order of magnitude.
- **Long-context tiers matter.** Above the tier threshold the input rate
  roughly doubles. One very long prompt can cost more than a day of short ones.
- **Duplicates are the trap.** Claude Code writes one log line per content
  block, each repeating the same usage. Count each message once, or the
  numbers inflate several-fold.

## Layout

- `src/collect.py` — parse session logs, dedupe by message + request ID.
- `src/pricing.py` — price a call at list rates, with cache and long-context tiers.
- `src/bucket.py` — hourly buckets, deterministic IDs, grace window, watermark.
- `src/report.py` — group by repo / model / day / month, CSV export.
- `src/run_demo.py` — the demo runner.
- `data/` — synthetic session logs and an example price table.
- `docs/how-it-works.md` — the full explainer: each step, why it exists,
  and the failure it prevents.
- `tests/` — checks for dedup, pricing math, bucket determinism, grace
  window, allowlist, and watermark.

## What production adds

More sources (Codex running-total diffs, compressed `.jsonl.zst` sessions,
OpenCode's own recorded cost), WSL log scanning, git-based repo matching with
an allowlist, scheduled sync every 15 minutes, self-update, and an event sink
(PostHog) for the hourly buckets. None of those are claimed here — the demo
is the counting mechanism, local only.
