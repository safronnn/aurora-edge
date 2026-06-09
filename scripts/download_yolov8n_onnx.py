"""
Скачивает yolov8n.onnx для OpenCV DNN (выход в формате YOLOv8).
Источник: публичная копия на Hugging Face (Kalray/yolov8).
Файл: ../models/yolov8n.onnx относительно этого скрипта.
"""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

URL = "https://huggingface.co/Kalray/yolov8/resolve/main/yolov8n.onnx"


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    out_dir = root / "models"
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / "yolov8n.onnx"
    if dst.is_file():
        print(f"уже есть {dst}")
        return

    try:
        print(f"загрузка {URL}")
        req = urllib.request.Request(
            URL,
            headers={"User-Agent": "Mozilla/5.0 (compatible; Aurora-edge-proto/1.0)"},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:  # noqa: S310
            dst.write_bytes(resp.read())
        print(f"OK -> {dst} ({dst.stat().st_size} байт)")
    except OSError as e:
        print(f"ошибка: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
