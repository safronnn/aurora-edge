"""
Агрегация нескольких прогонов: медиана метрик (§9 методики).
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median


def summarize_csv(path: Path) -> dict[str, dict]:
    if not path.is_file():
        return {}
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    if not rows:
        return {}
    by_mode: dict[str, list] = defaultdict(list)
    for r in rows:
        by_mode[r.get("mode", "?")].append(r)

    out: dict[str, dict] = {}
    for mode, rs in by_mode.items():
        n = len(rs)

        def avg(key: str, alt: str | None = None) -> float:
            total = 0.0
            for row in rs:
                val = row.get(key)
                if val in (None, ""):
                    val = row.get(alt) if alt else None
                total += float(val or 0)
            return total / n

        uplink = avg("uplink_bytes", "json_bytes")
        if mode == "B0":
            uplink = avg("jpeg_bytes")
        e2e_vals = sorted(float(r.get("e2e_ms") or 0) for r in rs)
        p95_i = max(0, int(len(e2e_vals) * 0.95) - 1)
        out[mode] = {
            "n": n,
            "avg_uplink_B": round(uplink, 1),
            "avg_json_B": round(avg("json_bytes"), 1),
            "avg_jpeg_local_B": round(avg("jpeg_bytes"), 1),
            "avg_infer_ms": round(avg("infer_ms"), 2),
            "avg_e2e_ms": round(avg("e2e_ms"), 2),
            "p95_e2e_ms": round(e2e_vals[p95_i], 2) if e2e_vals else 0.0,
            "eff_fps": round(n / 60.0, 2),
            "avg_dets": round(avg("num_detections"), 2),
        }
    return out


def median_stats(stats_list: list[dict[str, dict]]) -> dict[str, dict]:
    """Медиана по списку summary dict (один dict = один прогон)."""
    modes: set[str] = set()
    for s in stats_list:
        modes.update(s.keys())
    out: dict[str, dict] = {}
    keys = (
        "n",
        "avg_uplink_B",
        "avg_json_B",
        "avg_jpeg_local_B",
        "avg_infer_ms",
        "avg_e2e_ms",
        "p95_e2e_ms",
        "eff_fps",
        "avg_dets",
    )
    for mode in sorted(modes):
        if mode.startswith("_"):
            continue
        agg: dict[str, float | int] = {"repeats": len(stats_list)}
        for k in keys:
            vals = [s[mode][k] for s in stats_list if mode in s and s[mode].get(k) is not None]
            if not vals:
                continue
            if k == "n":
                agg[k] = int(round(median(vals)))
            else:
                agg[k] = round(median(vals), 2 if k != "avg_uplink_B" else 1)
        out[mode] = agg  # type: ignore[assignment]
    return out


def load_run_summary(run_dir: Path) -> dict:
    p = run_dir / "summary.json"
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8"))
    stats: dict[str, dict] = {}
    for csv in run_dir.glob("*_client.csv"):
        stats.update(summarize_csv(csv))
    return stats
