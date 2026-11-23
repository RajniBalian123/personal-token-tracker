"""Demo runner: collect, price, bucket, report — local only, sends nothing."""

from datetime import datetime, timezone
from pathlib import Path

from src.bucket import Watermark, bucketize
from src.collect import collect
from src.pricing import load_prices, price_call
from src.report import summarize, to_csv

ROOT = Path(__file__).resolve().parents[1]
EMAIL = "rajni.balian1@gmail.com"

# Working directory -> repo name. Only these repos are named; anything else
# is reported as (other).
REPO_MAP = {
    "/home/rajni/projects/kyc-compliance-rag": "rajnibalian123/kyc-compliance-rag",
    "/home/rajni/projects/knowledge-assistant-rag": "rajnibalian123/knowledge-assistant-rag",
}


def main() -> None:
    prices = load_prices(ROOT / "data" / "prices.json")
    allowlist = set(REPO_MAP.values())
    calls = collect(ROOT / "data" / "logs", REPO_MAP, allowlist)
    for call in calls:
        call.cost = price_call(call, prices)

    now = datetime.now(timezone.utc)
    buckets = bucketize(calls, EMAIL, now)

    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    watermark = Watermark(out / "state.json")
    new_buckets = watermark.new(buckets)
    watermark.mark(new_buckets)

    print(f"Calls collected (after dedupe): {len(calls)}")
    print(f"Hourly buckets: {len(buckets)} "
          f"({len(new_buckets)} new, {len(buckets) - len(new_buckets)} already sent)")
    for by in ("repo", "model", "day"):
        print(f"\nBy {by}:")
        print(f"{'Group':<45}{'Calls':>6}{'Input':>12}{'Output':>10}"
              f"{'Cache read':>13}{'Cost USD':>10}")
        for row in summarize(buckets, by):
            print(f"{row['group']:<45}{row['calls']:>6}{row['input']:>12,}"
                  f"{row['output']:>10,}{row['cache_read']:>13,}"
                  f"{row['cost_usd']:>10.4f}")
    total = sum(b.cost_usd for b in buckets)
    print(f"\nTotal API-equivalent cost: ${total:.4f} "
          "(list rates — apply each project's share to the real bill)")
    (out / "report.csv").write_text(
        to_csv(summarize(buckets, "repo")), encoding="utf-8")
    print(f"Wrote {out / 'report.csv'}; watermark in {out / 'state.json'}")


if __name__ == "__main__":
    main()
