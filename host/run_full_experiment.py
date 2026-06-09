"""
Полный эксперимент по §8–§9 методики на ЕДИНОЙ канонической сцене (§7.1).

Для каждого профиля uplink выполняет N повторов матрицы (B0 + M1…Sigma) через
`run_p0_benchmark.py --clip ...`, затем агрегирует:
  - медиану и p95 метрик по повторам (§9);
  - `delivery` = доставлено кадров / ожидалось (secs × fps);
  - `fidelity` = доля сохранённых наблюдений объектов относительно полнокадрового
    эталона P0 (M1@P0 для edge, B0@P0 для B0);
  - `K` = V_data↑(B0) / V_data↑(режим) по каждому профилю.

Результат: metrics/full_experiment/exp_<stamp>/{aggregate.json, ИТОГ_СВОДНАЯ.md}.

Примеры:
  # быстрый smoke (короткие прогоны)
  python host/run_full_experiment.py --profiles P0 P4 --repeats 2 --secs 4 --warmup 1
  # полный сбор результатов (симулированный edge на хосте — воспроизводимо без эмулятора)
  python host/run_full_experiment.py
  # на устройстве «Аврора» (нужен поднятый эмулятор + установленный RPM)
  python host/run_full_experiment.py --edge-backend aurora
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bench_aggregate import median_stats  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "host"
METRICS = ROOT / "metrics"
ALL_PROFILES = ("P0", "P1", "P2", "P3", "P4", "P5", "P6")
ALL_MODES = ("B0", "M1", "M2", "M3", "M4", "M5", "M6", "Sigma")
EDGE_MODES = "M1,M2,M3,M4,M5,M6,Sigma"


def run_one(profile: str, modes: str, clip: str, secs: float, warmup: float,
            backend: str, skip_b0: bool, tag: str) -> dict:
    cmd = [
        sys.executable, str(HOST / "run_p0_benchmark.py"),
        "--profile", profile,
        "--modes", modes,
        "--secs", str(secs),
        "--warmup", str(warmup),
        "--edge-backend", backend,
        "--tag", tag,
    ]
    if clip:
        cmd += ["--clip", clip]
    if skip_b0:
        cmd.append("--skip-b0")
    subprocess.run(cmd, cwd=str(ROOT), check=False)
    runs = sorted((METRICS / profile).glob(f"run_*{tag}"), key=lambda p: p.stat().st_mtime)
    if not runs:
        return {}
    sj = runs[-1] / "summary.json"
    return json.loads(sj.read_text(encoding="utf-8")) if sj.is_file() else {}


def total_instances(cell: dict) -> float:
    return float(cell.get("avg_dets", 0) or 0) * float(cell.get("n", 0) or 0)


def fmt(v, nd=1):
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.{nd}f}"
    return str(v)


def matrix_table(title: str, agg: dict, profiles: list[str], modes: list[str],
                 key, nd=1) -> list[str]:
    header = "| Режим | " + " | ".join(profiles) + " |"
    sep = "|-------|" + "|".join([":--:"] * len(profiles)) + "|"
    lines = [f"### {title}", "", header, sep]
    for m in modes:
        cells = []
        for p in profiles:
            cell = agg.get(p, {}).get(m)
            cells.append(fmt(key(cell), nd) if cell else "—")
        lines.append(f"| **{m}** | " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def main() -> None:
    ap = argparse.ArgumentParser(description="Полный эксперимент §8–§9 (повторы+агрегация+fidelity)")
    ap.add_argument("--profiles", nargs="+", default=list(ALL_PROFILES))
    ap.add_argument("--modes", default=EDGE_MODES, help="edge-режимы (B0 добавляется автоматически)")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--clip", default=str((ROOT / "assets" / "canonical_scene.mp4")))
    ap.add_argument("--secs", type=float, default=60.0)
    ap.add_argument("--warmup", type=float, default=5.0)
    ap.add_argument("--fps", type=float, default=8.0)
    ap.add_argument("--edge-backend", choices=("aurora", "simulated"), default="simulated")
    ap.add_argument("--skip-b0", action="store_true")
    args = ap.parse_args()

    clip = args.clip if args.clip and Path(args.clip).is_file() else ""
    if not clip:
        print(f"WARN: клип не найден ({args.clip}); прогоны пойдут с камеры/OBS", file=sys.stderr)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = METRICS / "full_experiment" / f"exp_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)

    edge_modes_list = [m.strip() for m in args.modes.split(",") if m.strip()]
    modes_all = (["B0"] if not args.skip_b0 else []) + edge_modes_list
    expected_frames = args.secs * args.fps

    raw: dict[str, list[dict]] = {}
    agg: dict[str, dict] = {}
    for p in args.profiles:
        per_repeat: list[dict] = []
        for r in range(1, args.repeats + 1):
            tag = f"exp_{stamp}_{p.lower()}_r{r}"
            print(f"\n{'='*64}\n  {p} | повтор {r}/{args.repeats} | backend={args.edge_backend}\n{'='*64}")
            summ = run_one(p, args.modes, clip, args.secs, args.warmup,
                           args.edge_backend, args.skip_b0, tag)
            if summ:
                per_repeat.append(summ)
        raw[p] = per_repeat
        agg[p] = median_stats(per_repeat) if per_repeat else {}
        # delivery
        for m, cell in agg[p].items():
            cell["delivery"] = round(min(1.0, float(cell.get("n", 0)) / expected_frames), 3) if expected_frames else None

    # fidelity (эталон полнокадрового P0)
    p0 = agg.get("P0", {})
    ref_edge = total_instances(p0.get("M1", {})) or max(
        (total_instances(p0.get(m, {})) for m in edge_modes_list), default=0.0
    )
    ref_b0 = total_instances(p0.get("B0", {})) or ref_edge
    for p in args.profiles:
        for m, cell in agg[p].items():
            ref = ref_b0 if m == "B0" else ref_edge
            cell["fidelity"] = round(min(1.0, total_instances(cell) / ref), 3) if ref else None

    # K vs B0 по каждому профилю
    for p in args.profiles:
        b0u = (agg[p].get("B0", {}) or {}).get("avg_uplink_B")
        for m, cell in agg[p].items():
            mu = cell.get("avg_uplink_B")
            cell["K_vs_B0"] = round(b0u / mu, 1) if (b0u and mu) else None

    aggregate = {
        "generated": stamp,
        "edge_backend": args.edge_backend,
        "repeats": args.repeats,
        "secs": args.secs,
        "fps": args.fps,
        "clip": clip,
        "profiles": args.profiles,
        "modes": modes_all,
        "aggregate": agg,
    }
    (out_dir / "aggregate.json").write_text(
        json.dumps(aggregate, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    clip_note = ""
    passport = Path(clip).with_suffix(".json") if clip else None
    if passport and passport.is_file():
        try:
            pj = json.loads(passport.read_text(encoding="utf-8"))
            clip_note = f" (SHA-256 `{pj['output']['sha256'][:12]}…`, {pj['output']['duration_s']} c)"
        except Exception:
            pass

    md = [
        "# Полный эксперимент — сводные результаты (§8–§9)",
        "",
        f"**Дата:** {datetime.now().strftime('%Y-%m-%d %H:%M')}  ",
        f"**Backend edge:** `{args.edge_backend}`  ",
        f"**Сцена:** каноническая §7.1 — `{Path(clip).name if clip else 'камера/OBS'}`{clip_note}  ",
        f"**Повторов на ячейку:** {args.repeats} (приведена медиана; задержки — медиана и p95)  ",
        f"**Длительность прогона:** {args.secs:.0f} c, fps {args.fps:.0f}, ожидалось ~{expected_frames:.0f} кадров  ",
        f"**Профили:** {', '.join(args.profiles)}  ",
        "",
        "> `delivery` — доля доставленных кадров от ожидаемых; `fidelity` — доля сохранённых "
        "наблюдений объектов относительно полнокадрового эталона P0 (M1@P0 для edge, B0@P0 для B0); "
        "`K` — кратность сокращения трафика относительно B0 на том же профиле.",
        "",
    ]
    md += matrix_table("V_data↑ — средний uplink, байт/кадр", agg, args.profiles, modes_all,
                       lambda c: c.get("avg_uplink_B"), nd=0)
    md += matrix_table("K — кратность сокращения трафика vs B0", agg, args.profiles, modes_all,
                       lambda c: c.get("K_vs_B0"), nd=1)
    md += matrix_table("L_e2e — средняя задержка, мс", agg, args.profiles, modes_all,
                       lambda c: c.get("avg_e2e_ms"), nd=1)
    md += matrix_table("L_e2e p95 — задержка, мс", agg, args.profiles, modes_all,
                       lambda c: c.get("p95_e2e_ms"), nd=1)
    md += matrix_table("eff_fps — эффективная частота кадров", agg, args.profiles, modes_all,
                       lambda c: c.get("eff_fps"), nd=2)
    md += matrix_table("delivery — доля доставленных кадров", agg, args.profiles, modes_all,
                       lambda c: c.get("delivery"), nd=3)
    md += matrix_table("fidelity — сохранение наблюдений объектов", agg, args.profiles, modes_all,
                       lambda c: c.get("fidelity"), nd=3)
    md += matrix_table("infer_ms — время инференса", agg, args.profiles, modes_all,
                       lambda c: c.get("avg_infer_ms"), nd=1)

    report = out_dir / "ИТОГ_СВОДНАЯ.md"
    report.write_text("\n".join(md) + "\n", encoding="utf-8")

    print(f"\n=== Полный эксперимент завершён ===")
    print(f"Каталог: {out_dir}")
    print(f"Сводка:  {report}")
    print(f"JSON:    {out_dir / 'aggregate.json'}")


if __name__ == "__main__":
    main()
