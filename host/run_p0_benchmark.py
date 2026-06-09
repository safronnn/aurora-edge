"""
Прогон P0–P4: B0 (хост) + M1…Sigma на устройстве «Аврora» + отчёт.

Edge-режимы по умолчанию: OBS → camera_bridge → ru.petrsu.auroraedge --benchmark → server.
Канал P1–P4 на uplink: `--link-profile` в bench (ПО-модель; tc netem на эмуляторе недоступен).
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median

from link_profiles import PROFILES

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "host"
METRICS = ROOT / "metrics"
MODES = ("M1", "M2", "M3", "M4", "M5", "M6", "Sigma")
CORE_MODES = ("M1", "M2", "M3", "M4")


def wait_server(url: str, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def summarize_csv(path: Path) -> dict:
    if not path.is_file():
        return {}
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    if not rows:
        return {}
    by_mode: dict[str, list] = defaultdict(list)
    for r in rows:
        by_mode[r.get("mode", "?")].append(r)

    out = {}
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


def write_report(
    run_dir: Path,
    profile: str,
    all_stats: dict,
    edge_backend: str,
    clip: str = "",
) -> Path:
    report = run_dir / f"ОТЧЁТ_{profile}.md"
    b0 = all_stats.get("B0", {})
    b0_uplink = b0.get("avg_uplink_B") or 0
    lp = PROFILES.get(profile.upper())
    if profile.upper() == "P0":
        ch_desc = "без ограничений (netem P0 на «Авроре»)"
    elif lp and edge_backend == "aurora":
        ch_desc = (
            f"ПО-профиль `--link-profile` на «Авроре» "
            f"({lp.rate_bps // 1000} kbps, delay {lp.delay_ms}±{lp.jitter_ms} ms, "
            f"loss {lp.loss * 100:.1f}%; tc netem на эмуляторе недоступен)"
        )
    elif lp:
        ch_desc = (
            f"модель канала (только B0): {lp.rate_bps // 1000} kbps, "
            f"delay {lp.delay_ms}±{lp.jitter_ms} ms, loss {lp.loss * 100:.1f}%"
        )
    else:
        ch_desc = profile

    edge_path = (
        "OBS → `camera_bridge` → **«Аврora»** (`--benchmark`) → `central_server`"
        if edge_backend == "aurora"
        else "`edge_uplink_client.py` (симуляция, устар.)"
    )
    b0_path = "`cloud_client.py` → POST /api/frame (без «Авроры»)"

    src_desc = (
        f"каноническая сцена §7.1 (`{clip}`, зациклена), fps=8, JPEG Q=80"
        if clip
        else "OBS Virtual Camera, fps=8, JPEG Q=80"
    )
    src_cell = f"`{clip}` (каноническая сцена §7.1, loop)" if clip else "OBS Virtual Camera (index 0)"

    lines = [
        f"# Прогон {profile} — профиль uplink",
        "",
        f"**Дата:** {datetime.now().strftime('%Y-%m-%d %H:%M')}  ",
        f"**Профиль:** {profile} ({ch_desc})  ",
        f"**Длительность прогона:** 60 с (+ прогрев 5 с для edge)  ",
        f"**Источник:** {src_desc}  ",
        f"**Модель:** YOLOv8n ONNX, 640×640  ",
        f"**Edge backend:** {edge_backend}  ",
        "",
        "## Условия",
        "",
        "| Параметр | Значение |",
        "|----------|----------|",
        f"| Источник | {src_cell} |",
        f"| B0 | {b0_path} |",
        f"| M1…Sigma | {edge_path} |",
        "| Сервер | `central_server.py` :9200 |",
        "",
        "## Сводная таблица (ось A — трафик, ось B — QoS)",
        "",
        "| Режим | N | V_data↑ (B) | JSON (B) | K vs B0 | infer (ms) | L_e2e avg (ms) | L_e2e p95 (ms) | eff_fps | dets |",
        "|-------|--:|------------:|---------:|--------:|-----------:|---------------:|---------------:|--------:|-----:|",
    ]

    for mode in ("B0",) + tuple(m for m in MODES if m in all_stats):
        s = all_stats.get(mode, {})
        if not s:
            continue
        k = ""
        if b0_uplink and mode != "B0" and s.get("avg_uplink_B"):
            k = f"{b0_uplink / s['avg_uplink_B']:.1f}×"
        lines.append(
            f"| **{mode}** | {s.get('n', 0)} | {s.get('avg_uplink_B', 0):.1f} | "
            f"{s.get('avg_json_B', 0):.1f} | {k} | {s.get('avg_infer_ms', 0):.2f} | "
            f"{s.get('avg_e2e_ms', 0):.2f} | {s.get('p95_e2e_ms', 0):.2f} | "
            f"{s.get('eff_fps', 0):.2f} | {s.get('avg_dets', 0):.1f} |"
        )

    lines += [
        "",
        "## Интерпретация",
        "",
        "- **B0** — cloud offload: в uplink уходит полный JPEG (~десятки КБ/кадр).",
        "- **M1** — edge на «Аврora»: JSON-результат вместо кадра; выигрыш по `V_data` = **K**.",
        "- **M2** — qCompress JSON; `V_data` = wire-байты.",
        "- **M3** — адаптивный пропуск при медленном uplink.",
        "- **M4** — приоритизация person / conf≥55%.",
        "- **M5** — событийная передача (нужен движущийся OBS-клип).",
        "- **Sigma** — M2+M3+M4+M5.",
        "",
        "## Файлы прогона",
        "",
    ]
    for p in sorted(run_dir.glob("*")):
        if p.is_file():
            lines.append(f"- `{p.name}`")

    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Серия прогонов P0 + отчёт")
    parser.add_argument("--profile", default="P0")
    parser.add_argument("--modes", default=",".join(MODES), help="M1,M2,... или core")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument(
        "--clip",
        default="",
        help="Видеофайл канонической сцены §7.1 (напр. assets/canonical_scene.mp4). "
        "Подаётся в мост и в B0 с зацикливанием; иначе используется камера/OBS.",
    )
    parser.add_argument("--fps", type=float, default=8.0)
    parser.add_argument("--secs", type=float, default=60.0)
    parser.add_argument("--warmup", type=float, default=5.0)
    parser.add_argument("--skip-b0", action="store_true")
    parser.add_argument("--skip-edge", action="store_true")
    parser.add_argument(
        "--edge-backend",
        choices=("aurora", "simulated"),
        default="aurora",
        help="aurora = устройство «Аврora» + netem; simulated = edge_uplink_client (legacy)",
    )
    parser.add_argument("--tag", default="", help="метка прогона (repeat1, m3fix, …)")
    args = parser.parse_args()
    if args.modes.strip().lower() == "core":
        edge_modes = CORE_MODES
    else:
        edge_modes = tuple(m.strip() for m in args.modes.split(",") if m.strip())

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    tag = f"_{args.tag}" if args.tag else ""
    run_dir = METRICS / args.profile / f"run_{stamp}{tag}"

    from server_util import flush_server_csv, wait_port_free

    if args.edge_backend == "aurora" and not args.skip_edge:
        from aurora_device import ensure_ready, run_edge_mode, start_camera_bridge, stop_process

        ensure_ready()

    wait_port_free(9200)
    run_dir.mkdir(parents=True, exist_ok=True)

    clip = args.clip.strip()
    if clip and not Path(clip).is_file():
        print(f"WARN: клип не найден: {clip} — используется камера/OBS", file=sys.stderr)
        clip = ""

    bridge_proc = None
    if args.edge_backend == "aurora" and not args.skip_edge:
        bridge_proc = start_camera_bridge(args.camera, args.fps, video=clip or None, loop=bool(clip))
        time.sleep(1.5)

    server = subprocess.Popen(
        [sys.executable, str(HOST / "central_server.py"), "--csv", str(run_dir / "_server_active.csv")],
        cwd=str(ROOT),
    )
    stats_url = "http://127.0.0.1:9200/api/stats"
    if not wait_server(stats_url):
        server.terminate()
        print("central_server не поднялся", file=sys.stderr)
        raise SystemExit(1)

    all_stats: dict[str, dict] = {}

    try:
        if not args.skip_b0:
            print("\n>>> B0 cloud offload (60 с)")
            b0_cmd = [
                sys.executable,
                str(HOST / "cloud_client.py"),
                "--fps",
                str(args.fps),
                "--benchmark-secs",
                str(args.secs),
                "--benchmark-csv",
                str(run_dir / "B0_client.csv"),
                "--link-profile",
                args.profile,
                "--warmup-secs",
                str(args.warmup),
            ]
            if clip:
                b0_cmd += ["--video", clip, "--loop"]
            else:
                b0_cmd += ["--camera", str(args.camera)]
            subprocess.run(b0_cmd, cwd=str(ROOT), check=False)
            # остановить сервер и сохранить CSV B0
            flush_server_csv()
            server.terminate()
            server.wait(timeout=10)
            b0_server = run_dir / "B0_server.csv"
            active = run_dir / "_server_active.csv"
            if active.is_file():
                active.replace(b0_server)
            all_stats.update(summarize_csv(b0_server))
            if not all_stats.get("B0") and (run_dir / "B0_client.csv").is_file():
                all_stats.update(summarize_csv(run_dir / "B0_client.csv"))

            server = subprocess.Popen(
                [sys.executable, str(HOST / "central_server.py"), "--csv", str(run_dir / "_server_active.csv")],
                cwd=str(ROOT),
            )
            wait_server(stats_url)

        if not args.skip_edge:
            for mode in edge_modes:
                print(f"\n>>> Edge режим {mode} ({args.profile}) [{args.edge_backend}]")
                if args.edge_backend == "aurora":
                    code, out = run_edge_mode(mode, args.profile, args.secs, args.warmup)
                    if code != 0:
                        print(f"WARN: aurora bench {mode} exit {code}", file=sys.stderr)
                else:
                    edge_cmd = [
                        sys.executable,
                        str(HOST / "edge_uplink_client.py"),
                        "--mode",
                        mode,
                        "--fps",
                        str(args.fps),
                        "--warmup-secs",
                        str(args.warmup),
                        "--benchmark-secs",
                        str(args.secs),
                        "--benchmark-csv",
                        str(run_dir / f"{mode}_client.csv"),
                        "--link-profile",
                        args.profile,
                    ]
                    if clip:
                        edge_cmd += ["--video", clip, "--loop"]
                    else:
                        edge_cmd += ["--camera", str(args.camera)]
                    subprocess.run(edge_cmd, cwd=str(ROOT), check=False)
                flush_server_csv()
                server.terminate()
                server.wait(timeout=10)
                mode_csv = run_dir / f"{mode}_server.csv"
                active = run_dir / "_server_active.csv"
                if active.is_file():
                    active.replace(mode_csv)
                mode_stats = summarize_csv(mode_csv)
                if mode in mode_stats:
                    all_stats[mode] = mode_stats[mode]
                elif mode_stats:
                    all_stats.update(mode_stats)
                client_csv = run_dir / f"{mode}_client.csv"
                if mode not in all_stats and client_csv.is_file():
                    cs = summarize_csv(client_csv)
                    if mode in cs:
                        all_stats[mode] = cs[mode]

                if mode != edge_modes[-1]:
                    server = subprocess.Popen(
                        [sys.executable, str(HOST / "central_server.py"), "--csv", str(run_dir / "_server_active.csv")],
                        cwd=str(ROOT),
                    )
                    wait_server(stats_url)
    finally:
        if server.poll() is None:
            flush_server_csv()
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
        if bridge_proc is not None:
            from aurora_device import stop_process

            stop_process(bridge_proc)

    summary_json = run_dir / "summary.json"
    summary_json.write_text(json.dumps(all_stats, ensure_ascii=False, indent=2), encoding="utf-8")
    report = write_report(run_dir, args.profile, all_stats, args.edge_backend, clip)

    print(f"\n=== Готово ===")
    print(f"Каталог: {run_dir}")
    print(f"Отчёт:   {report}")
    print(json.dumps(all_stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
