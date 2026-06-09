"""
Центральный сервер стенда (Сценарий 1).

  POST /api/frame  — B0 cloud offload: сырой JPEG, инференс на сервере
  POST /api/result — M1+ edge: JSON с детекциями с узла «Аврора»
  GET  /api/stats  — агрегаты текущей сессии

Логирует метрики в CSV для сравнения методов (см. Методика_сравнения_...md).
"""

from __future__ import annotations

import argparse
import asyncio
import atexit
import csv
import json
import sys
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from aiohttp import web

# yolo_onnx из edge/
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "edge"))
from yolo_onnx import infer_bgr, load_net  # noqa: E402


@dataclass
class SessionStats:
    rows: list[dict] = field(default_factory=list)
    n: int = 0

    def record(self, row: dict) -> None:
        self.n += 1
        row["seq"] = self.n
        row["ts"] = time.time()
        self.rows.append(row)

    def summary(self) -> dict:
        if not self.rows:
            return {"n": 0}
        modes: dict[str, list] = {}
        for r in self.rows:
            modes.setdefault(r.get("mode", "?"), []).append(r)
        out = {"total": self.n, "by_mode": {}}
        for mode, rs in modes.items():
            avg_jpeg = sum(r.get("jpeg_bytes", 0) for r in rs) / len(rs)
            avg_json = sum(r.get("json_bytes", 0) for r in rs) / len(rs)
            avg_uplink = sum(r.get("uplink_bytes", r.get("json_bytes", 0)) for r in rs) / len(rs)
            avg_infer = sum(r.get("infer_ms", 0) for r in rs) / len(rs)
            avg_e2e = sum(r.get("e2e_ms", 0) for r in rs) / len(rs)
            out["by_mode"][mode] = {
                "count": len(rs),
                "avg_jpeg_bytes": round(avg_jpeg, 1),
                "avg_json_bytes": round(avg_json, 1),
                "avg_uplink_bytes": round(avg_uplink, 1),
                "avg_infer_ms": round(avg_infer, 2),
                "avg_e2e_ms": round(avg_e2e, 2),
            }
        return out

    def save_csv(self, path: Path) -> None:
        if not self.rows:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        keys = list(self.rows[0].keys())
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(self.rows)
        print(f"[server] CSV: {path.resolve()}")


def decode_jpeg(payload: bytes) -> np.ndarray | None:
    arr = np.frombuffer(payload, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def decode_edge_payload(raw: bytes, headers) -> tuple[dict, int, int]:
    """Разбор JSON или Qt-qCompress (zlib + 4-байтный заголовок размера)."""
    uplink_bytes = len(raw)
    if headers.get("X-Qt-Compressed") == "1":
        text = zlib.decompress(raw[4:]).decode("utf-8")
        data = json.loads(text)
        json_bytes = len(text.encode("utf-8"))
        return data, uplink_bytes, json_bytes
    text = raw.decode("utf-8")
    data = json.loads(text)
    return data, uplink_bytes, uplink_bytes


def make_app(net: cv2.dnn.Net, stats: SessionStats, csv_path: Path | None = None) -> web.Application:
    app = web.Application()
    app["net"] = net
    app["stats"] = stats
    app["csv_path"] = csv_path

    async def handle_frame(request: web.Request) -> web.Response:
        """B0: cloud offload — сервер получает JPEG и считает YOLO."""
        t0 = time.perf_counter()
        jpeg = await request.read()
        frame = decode_jpeg(jpeg)
        if frame is None:
            return web.json_response({"error": "jpeg decode failed"}, status=400)
        dets, _ = infer_bgr(frame, app["net"])
        infer_ms = (time.perf_counter() - t0) * 1000.0
        e2e_ms = infer_ms  # для B0 e2e ≈ infer + приём
        body = {
            "mode": "B0",
            "detections": dets,
            "infer_ms": round(infer_ms, 2),
            "shape": list(frame.shape[:2]),
        }
        raw = json.dumps(body, ensure_ascii=False)
        app["stats"].record(
            {
                "mode": "B0",
                "jpeg_bytes": len(jpeg),
                "json_bytes": len(raw.encode("utf-8")),
                "uplink_bytes": len(jpeg),
                "infer_ms": round(infer_ms, 2),
                "e2e_ms": round(e2e_ms, 2),
                "num_detections": len(dets),
                "client_ms": float(request.headers.get("X-Client-Ms", 0) or 0),
            }
        )
        return web.Response(text=raw, content_type="application/json")

    async def handle_result(request: web.Request) -> web.Response:
        """M1+: edge — узел «Аврора» прислал JSON с детекциями."""
        t_recv = time.perf_counter()
        raw = await request.read()
        try:
            data, uplink_bytes, json_bytes = decode_edge_payload(raw, request.headers)
        except (json.JSONDecodeError, UnicodeDecodeError, zlib.error, IndexError):
            return web.json_response({"error": "invalid payload"}, status=400)

        mode = str(data.get("mode", "M1"))
        infer_ms = float(data.get("infer_ms", 0))
        dets = data.get("detections") or []
        client_e2e = float(data.get("client_e2e_ms", 0) or 0)
        server_ms = (time.perf_counter() - t_recv) * 1000.0

        app["stats"].record(
            {
                "mode": mode,
                "jpeg_bytes": int(data.get("jpeg_bytes", 0)),
                "json_bytes": json_bytes,
                "uplink_bytes": uplink_bytes,
                "compressed": request.headers.get("X-Qt-Compressed") == "1",
                "infer_ms": round(infer_ms, 2),
                "e2e_ms": round(client_e2e if client_e2e > 0 else server_ms, 2),
                "num_detections": len(dets),
                "frame_id": int(data.get("frame_id", 0)),
            }
        )
        print(
            f"[server] {mode} frame={data.get('frame_id', 0)} "
            f"uplink={uplink_bytes} B (JSON {json_bytes} B, лок. JPEG {data.get('jpeg_bytes', 0)} B), "
            f"dets={len(dets)}, infer={infer_ms:.0f} ms, e2e={client_e2e:.0f} ms"
        )
        return web.json_response({"ok": True, "received": len(dets)})

    async def handle_stats(request: web.Request) -> web.Response:
        return web.json_response(app["stats"].summary())

    async def handle_save(request: web.Request) -> web.Response:
        path = app.get("csv_path")
        if path:
            app["stats"].save_csv(path)
        return web.json_response({"ok": True, "n": app["stats"].n, "csv": str(path or "")})

    app.router.add_post("/api/frame", handle_frame)
    app.router.add_post("/api/result", handle_result)
    app.router.add_get("/api/stats", handle_stats)
    app.router.add_post("/api/save", handle_save)
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Центральный сервер стенда (B0 + M1+)")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9200)
    parser.add_argument(
        "--model",
        type=Path,
        default=ROOT / "models" / "yolov8n.onnx",
        help="ONNX для режима B0 (cloud infer)",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        default=ROOT / "metrics" / "central_server.csv",
        help="Куда писать построчный лог",
    )
    args = parser.parse_args()

    if not args.model.is_file():
        print(f"Модель не найдена: {args.model}", file=sys.stderr)
        print("Запустите: python scripts/download_yolov8n_onnx.py", file=sys.stderr)
        raise SystemExit(1)

    net = load_net(str(args.model))
    stats = SessionStats()
    app = make_app(net, stats, args.csv)
    atexit.register(lambda: stats.save_csv(args.csv))

    print(f"[server] http://{args.host}:{args.port}")
    print(f"[server] B0: POST /api/frame (JPEG)")
    print(f"[server] M1+: POST /api/result (JSON)")
    print(f"[server] GET  /api/stats — счётчик текущей сессии")
    print(f"[server] модель B0: {args.model}")
    print(f"[server] CSV при выходе (Ctrl+C): {args.csv}")

    try:
        web.run_app(app, host=args.host, port=args.port, print=None)
    except KeyboardInterrupt:
        pass
    finally:
        stats.save_csv(args.csv)
        s = stats.summary()
        print(f"\n=== сводка сервера ===\n{json.dumps(s, ensure_ascii=False, indent=2)}")


if __name__ == "__main__":
    main()
