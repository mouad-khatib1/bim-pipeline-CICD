"""Write the pipeline outputs: the curated table, the quarantine, a Markdown summary, run metadata and the HTML report.

output/
  daily_store_revenue.csv   the curated table (one row per day x store x category)
  quarantine.csv            every rejected line with its reason
  run_metadata.json         counters + commit + environment: what the smoke test and the monitor read
  summary.md                shown on the GitHub Actions run page
  index.html                the report published on GitHub Pages (production)
"""

from __future__ import annotations

import html
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd


def write_outputs(output_dir: Path, daily: pd.DataFrame, rejected: pd.DataFrame, stats: dict) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    daily.to_csv(output_dir / "daily_store_revenue.csv", index=False)
    rejected.to_csv(output_dir / "quarantine.csv", index=False)

    git_sha = os.environ.get("GIT_SHA", "local")[:7]
    env = os.environ.get("BIM_ENV", "local")
    metadata = {
        **stats,
        "env": env,
        "git_sha": git_sha,
        "image": os.environ.get("IMAGE", "local"),
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    (output_dir / "run_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    (output_dir / "summary.md").write_text(summary_markdown(stats, rejected, git_sha, env), encoding="utf-8")
    (output_dir / "index.html").write_text(report_html(daily, metadata), encoding="utf-8")


def summary_markdown(stats: dict, rejected: pd.DataFrame, git_sha: str, env: str) -> str:
    status = "✅ all quality checks passed" if not stats["failures"] else "❌ quality gate FAILED"
    lines = [
        f"## BIM daily revenue ({env}): {status}",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Source files | {stats['files']} |",
        f"| Raw lines | {stats['raw_lines']:,} |",
        f"| Duplicates removed | {stats['duplicates_removed']:,} |",
        f"| Quarantined lines | {stats['rejected_lines']:,} |",
        f"| Valid lines | {stats['valid_lines']:,} |",
        f"| Rows (day x store x category) | {stats['daily_rows']:,} |",
        f"| Revenue | {stats['revenue_mad']:,.2f} MAD |",
        f"| Commit | `{git_sha}` |",
        "",
    ]
    if stats["failures"]:
        lines += ["### Why the gate failed", ""] + [f"- {f}" for f in stats["failures"]] + [""]
    if not rejected.empty:
        top = rejected.groupby(["source_file", "reject_reason"]).size().reset_index(name="lines")
        lines += ["### Quarantine", "", "| File | Reason | Lines |", "|---|---|---|"]
        lines += [f"| {r.source_file} | {r.reject_reason} | {r.lines} |" for r in top.itertuples()]
    return "\n".join(lines) + "\n"


CSS = """
body {
  font-family: -apple-system, "Segoe UI", Arial, sans-serif;
  background: #0A1626;
  color: #C7D1DC;
  margin: 0;
  padding: 32px 16px;
}
main {
  max-width: 880px;
  margin: 0 auto;
}
h1 {
  color: #fff;
  font-weight: 600;
  margin: 0 0 6px;
}
.env {
  display: inline-block;
  padding: 2px 10px;
  border-radius: 12px;
  border: 1px solid #2ECC71;
  color: #2ECC71;
  font-size: 12px;
  text-transform: uppercase;
}
.env.dev {
  border-color: #F2C94C;
  color: #F2C94C;
}
.kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  margin: 24px 0;
}
.kpi {
  background: #16283F;
  border: 1px solid #24405F;
  border-radius: 8px;
  padding: 14px;
}
.kpi b {
  display: block;
  color: #2ECC71;
  font-size: 22px;
}
.row {
  display: grid;
  grid-template-columns: 200px 1fr 110px;
  align-items: center;
  gap: 10px;
  margin: 6px 0;
}
.bar {
  height: 14px;
  background: #2ECC71;
  border-radius: 3px;
}
.val, td:not(:first-child), th:not(:first-child) {
  text-align: right;
  font-family: Consolas, monospace;
}
small {
  color: #8496A8;
}
table {
  width: 100%;
  border-collapse: collapse;
}
td, th {
  padding: 6px 8px;
  border-bottom: 1px solid #24405F;
  text-align: left;
}
footer {
  margin-top: 28px;
  font-size: 12px;
  color: #8496A8;
  font-family: Consolas, monospace;
}
"""


def report_html(daily: pd.DataFrame, meta: dict) -> str:
    """A single self-contained page (no JavaScript, no CDN): revenue per store as bars, per category as a table."""
    per_store = (
        daily.groupby(["store_name", "city"], as_index=False)["revenue"].sum().sort_values("revenue", ascending=False)
    )
    per_cat = daily.groupby("category", as_index=False).agg(items=("items", "sum"), revenue=("revenue", "sum"))
    per_cat = per_cat.sort_values("revenue", ascending=False)
    top = float(per_store["revenue"].max()) if not per_store.empty else 1.0
    first = str(daily["sales_date"].min()) if not daily.empty else "-"
    last = str(daily["sales_date"].max()) if not daily.empty else "-"

    bars = "\n".join(
        f'<div class="row"><span class="lbl">{html.escape(r.store_name)} <small>{html.escape(r.city)}</small></span>'
        f'<span class="bar" style="width:{r.revenue / top * 100:.1f}%"></span>'
        f'<span class="val">{r.revenue:,.2f}</span></div>'
        for r in per_store.itertuples()
    )
    cats = "\n".join(
        f"<tr><td>{html.escape(r.category)}</td><td>{r.items:,}</td><td>{r.revenue:,.2f}</td></tr>"
        for r in per_cat.itertuples()
    )
    ok = not meta["failures"]
    badge = "quality gate passed" if ok else "quality gate FAILED"
    env = html.escape(meta["env"])
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BIM daily revenue</title>
<style>
{CSS}
</style>
</head>
<body>
<main>
  <h1>BIM daily revenue</h1>
  <span class="env {env}">{env}</span> <small>{first} &rarr; {last} &middot; {badge}</small>
  <div class="kpis">
    <div class="kpi"><b>{meta["revenue_mad"]:,.2f}</b>revenue (MAD)</div>
    <div class="kpi"><b>{meta["valid_lines"]:,}</b>valid checkout lines</div>
    <div class="kpi"><b>{meta["rejected_lines"]:,}</b>lines in quarantine</div>
    <div class="kpi"><b>{meta["files"]}</b>source files</div>
  </div>
  <h2>Revenue per store (MAD)</h2>
  {bars}
  <h2>Revenue per category</h2>
  <table><tr><th>Category</th><th>Items</th><th>Revenue (MAD)</th></tr>
  {cats}
  </table>
  <p><a href="daily_store_revenue.csv" style="color:#2ECC71">daily_store_revenue.csv</a> &middot;
     <a href="run_metadata.json" style="color:#2ECC71">run_metadata.json</a></p>
  <footer>commit {html.escape(meta["git_sha"])} &middot; image {html.escape(meta["image"])}
    &middot; built {meta["built_at"]}</footer>
</main>
</body>
</html>
"""
