"""
B0 — cloud offload: OBS → центральный сервер (POST /api/frame).

Камера стримит JPEG напрямую в облако/центр; инференс на сервере.
Эталон для сравнения с edge-режимом (M1) на узле «Аврора».
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import requests

from link_profiles import LinkDropError, get_profile, simulate_downlink, simulate_uplink


@dataclass
class BenchStats:
    n: int = 0
    sum_jpeg: float = 0.0
    sum_json: float = 0.0
    sum_infer: float = 0.0
    sum_e2e: float = 0.0
    rows: list[dict] = field(default_factory=list)

    def record(self, *, jpeg: int, json_b: int, infer: float, e2e: float, nd: int, store: bool) -> None:
        self.n += 1
        self.sum_jpeg += jpeg
        self.sum_json += json_b
        self.sum_infer += infer
        self.sum_e2e += e2e
        if store:
            self.rows.append(
                {
                    "frame": self.n,
                    "mode": "B0",
                    "jpeg_bytes": jpeg,
                    "json_bytes": json_b,
                    "infer_ms": round(infer, 2),
                    "e2e_ms": round(e2e, 2),
                    "num_detections": nd,
                }
            )

    def print_summary(self, duration: float, label: str) -> None:
        if self.n == 0:
            print("Нет кадров")
            return
        aj = self.sum_jpeg / self.n
        ajn = self.sum_json / self.n
        print(f"\n=== B0 cloud offload{(' — ' + label) if label else ''} ===")
        print(f"кадров: {self.n}, fps~{self.n / duration:.2f}")
        print(f"средний JPEG (uplink): {aj:.0f} B ({aj/1024:.1f} КБ)")
        print(f"средний JSON (downlink): {ajn:.0f} B")
        print(f"средний infer_ms (сервер): {self.sum_infer / self.n:.2f}")
        print(f"средний e2e_ms: {self.sum_e2e / self.n:.2f}")

    def save_csv(self, path: Path) -> None:
        if not self.rows:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(self.rows[0].keys()))
            w.writeheader()
            w.writerows(self.rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="B0: OBS → central_server /api/frame")
    parser.add_argument("--url", default="http://127.0.0.1:9200/api/frame")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--video", help="Видеофайл (каноническая сцена §7.1); приоритетнее --camera")
    parser.add_argument("--loop", action="store_true", help="Зацикливать видеофайл")
    parser.add_argument("--backend", default="dshow", choices=("dshow", "msmf", "default"))
    parser.add_argument("--jpeg-quality", type=int, default=80)
    parser.add_argument("--fps", type=float, default=8.0)
    parser.add_argument("--benchmark-secs", type=float, default=60.0)
    parser.add_argument("--benchmark-csv", type=Path, default=None)
    parser.add_argument("--benchmark-label", default="B0-cloud")
    parser.add_argument("--link-profile", default="P0", help="P0|P1|P2|P3|P4|P5|P6")
    parser.add_argument("--warmup-secs", type=float, default=0.0, help="Прогрев до начала измерения")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    backend = cv2.CAP_DSHOW if args.backend == "dshow" else cv2.CAP_MSMF if args.backend == "msmf" else cv2.CAP_ANY
    use_file = bool(args.video)
    loop_video = use_file and args.loop
    cap = cv2.VideoCapture(args.video) if use_file else cv2.VideoCapture(args.camera, backend)
    if not cap.isOpened():
        print(f"Источник не открыт: {args.video if use_file else f'camera {args.camera}'}", file=sys.stderr)
        raise SystemExit(1)

    enc = [int(cv2.IMWRITE_JPEG_QUALITY), max(1, min(100, args.jpeg_quality))]
    interval = 1.0 / args.fps if args.fps > 0 else 0.0
    bench = BenchStats()
    link = get_profile(args.link_profile)
    drops = 0
    if args.warmup_secs > 0:
        print(f"[B0] warmup {args.warmup_secs}s")
        time.sleep(args.warmup_secs)
    measure_t0 = time.perf_counter()
    deadline = measure_t0 + args.benchmark_secs if args.benchmark_secs > 0 else None
    store = args.benchmark_csv is not None

    try:
        while deadline is None or time.perf_counter() < deadline:
            loop_t = time.perf_counter()
            ok, frame = cap.read()
            if not ok:
                if loop_video:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                time.sleep(0.05)
                continue
            ok_b, buf = cv2.imencode(".jpg", frame, enc)
            if not ok_b:
                continue
            jpeg = buf.tobytes()
            elapsed = time.perf_counter() - measure_t0
            try:
                simulate_uplink(link, len(jpeg), elapsed)
            except LinkDropError:
                drops += 1
                continue
            t_send = time.perf_counter()
            r = requests.post(
                args.url,
                data=jpeg,
                headers={"Content-Type": "image/jpeg", "X-Client-Ms": str(round(t_send * 1000))},
                timeout=120,
            )
            simulate_downlink(link, len(r.content))
            e2e = (time.perf_counter() - t_send) * 1000.0
            if r.status_code != 200:
                print("HTTP", r.status_code, r.text[:200], file=sys.stderr)
                continue
            data = r.json()
            infer = float(data.get("infer_ms", 0))
            dets = data.get("detections") or []
            jb = len(r.content)
            bench.record(jpeg=len(jpeg), json_b=jb, infer=infer, e2e=e2e, nd=len(dets), store=store)
            if args.verbose and bench.n % 10 == 0:
                print(f"frame={bench.n} jpeg={len(jpeg)} infer={infer:.0f}ms e2e={e2e:.0f}ms dets={len(dets)}")
            if interval > 0:
                s = time.perf_counter() - loop_t
                if interval - s > 0:
                    time.sleep(interval - s)
    except KeyboardInterrupt:
        print("\nостановка")
    finally:
        cap.release()
        dur = max(0.001, time.perf_counter() - measure_t0)
        if drops:
            print(f"потерь uplink (модель канала): {drops}")
        bench.print_summary(dur, args.benchmark_label)
        if args.benchmark_csv:
            bench.save_csv(args.benchmark_csv)


if __name__ == "__main__":
    main()
