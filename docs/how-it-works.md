# How token counting works

A step-by-step explainer of how I calculate token usage for my personal
projects, using the same design as tokscan. Each step exists because a simpler
version gets the number wrong.

## 1. The logs already exist

Coding agents write token counts to local log files as they work:

| Tool | Where it reads |
|---|---|
| Claude Code | `~/.claude/projects/**/*.jsonl` |
| Codex | `~/.codex/sessions/**/*.jsonl`, compressed `.jsonl.zst` for older sessions |
| OpenCode | its local database |

No API keys, no proxies, no change to how you work. The agent logs the call;
the tracker reads the log. `tokscan report` is local only — it shows your own
usage and sends nothing.

## 2. Deduplicate first, or the numbers lie

Claude Code writes one log line per content block, and every line repeats the
same usage for the whole message. Count lines and you count the same call
several times over. The fix: keep one row per message ID + request ID.

Codex has the opposite shape: it logs running totals, so the tracker takes
the difference between consecutive snapshots. Same rule, different direction —
one call, one row, whatever the log format.

## 3. Price at list rates — and price the cache

Each call is priced at the model's API list rates:

```
cost = input × input_rate
     + output × output_rate
     + cache_read × cache_read_rate
     + cache_write_5m × cache_write_rate
     + cache_write_1h × cache_write_1h_rate
```

Two details decide whether the total is honest:

- **Cache read is cheap, cache write is not.** Cache reads typically cost a
  tenth of fresh input; 5-minute cache writes cost about 1.25× input, and
  1-hour writes about 2×. Most tokens in a long session are cache reads, so
  ignoring the cache rates overstates cost by an order of magnitude.
- **Long-context tiers.** Above a threshold (e.g. 200k prompt tokens) the
  input rate roughly doubles. The tier is chosen from the prompt size —
  input + cache read + cache writes — not from the output.

These are **API-equivalent dollars, not real spend.** My subscriptions cost
less than list. To cost a project, I take its share of total
API-equivalent dollars and apply that share to the real subscription bill.
That gives a fair split without pretending list rates are what I paid.

## 4. Bucket by hour, with a deterministic ID

Usage is grouped into one bucket per (identity, source log, model, repo,
branch, UTC hour). The bucket's ID is a SHA-256 of that key — so if a sync
dies halfway and the same bucket is sent again, the receiver drops the repeat
instead of double-counting it. Each log file also carries a watermark, so an
hour is never sent twice.

## 5. Only complete hours, with a grace period

Only UTC hours that have fully ended are sent, plus a 5-minute grace period —
so the data lags by up to about 1 hour 20 minutes. Sending a live hour would
mean sending partial numbers and then correcting them; the grace period keeps
every bucket final when it is sent.

## 6. Repo matching, with an allowlist

The tracker matches each session to its git repo (via the `origin` remote).
Repos on the allowlist are reported by name; anything else is reported as
`(other)`, with no name and no branch. Usage is never silently attributed to
the wrong project, and private repo names never leak into a shared report.

## 7. Report locally, by whatever cut matters

The report groups the buckets by repo, model, branch, issue, day, or month,
and exports CSV. Typical questions it answers:

- Which project used the most tokens this month — and was it the model, or
  the volume?
- How much of the cost is cache reads (cheap) vs. fresh input and output?
- Which model is actually cheapest per completed task, not per token?
- What share of the subscription bill belongs to each project?

## What can still go wrong

- **A model with no price entry** leaves cost blank rather than inventing a
  rate. Unknown is better than wrong.
- **A deleted worktree** has no git remote to match; the tracker falls back
  to the recorded remote, then to the worktree name, then to `gone:<folder>` —
  visible, not silently dropped.
- **Cursor keeps no token counts on disk**, so it needs an admin API instead
  of log reading. A tracker that claims to cover it from logs is guessing.
