"""Silicon Data GPU rental indexes for LOCAL viewing only.

    python -m aiind.local_silicondata   # -> site/local/silicondata.json (gitignored)

Silicon Data's terms of use allow downloading site contents for personal,
non-commercial use but forbid redistributing them or keeping them in a database
without written consent. This repository and its GitHub Pages site are public,
so this is deliberately not a collector: it is absent from REGISTRY, the daily
workflow never runs it, nothing goes into data/, and the one output file is
gitignored and overwritten on each run. The page shows it only on localhost.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

import httpx

from .collectors.base import GENERIC_USER_AGENT
from .signals import Pt, summary
from .store import ROOT

BASE = "https://www.silicondata.com/products/silicon-index/"
GPUS = {"h100": "H100", "h200": "H200", "b200": "B200", "b300": "B300"}
OUT = ROOT / "site" / "local" / "silicondata.json"

ROW = re.compile(r'<th scope="row">([A-Z][a-z]{2} \d{1,2}, \d{4})</th><td>\$?([\d.,]+)</td>')


def parse_page(html: str) -> list[Pt]:
    """The page carries its last ~30 daily readings as an HTML table."""
    pts = {}
    for day, price in ROW.findall(html.replace("<!-- -->", "")):
        pts[datetime.strptime(day, "%b %d, %Y").date().isoformat()] = float(price.replace(",", ""))
    return sorted(pts.items())


def main() -> int:
    today = datetime.now(timezone.utc).date()
    lines, rows = [], []
    with httpx.Client(timeout=60, headers={"User-Agent": GENERIC_USER_AGENT}, follow_redirects=True) as c:
        for slug, label in GPUS.items():
            r = c.get(BASE + slug)
            r.raise_for_status()
            pts = parse_page(r.text)
            if not pts:
                raise ValueError(f"{slug}: no price table found, the page layout has probably changed")
            lines.append({"name": label, "x": [d for d, _ in pts], "y": [v for _, v in pts]})
            rows.append(summary(label, pts, today))
            print(f"[silicondata] {label}: {len(pts)} days, last {pts[-1]}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"lines": lines, "rows": rows}, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
