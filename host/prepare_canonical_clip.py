"""
Подготовка КАНОНИЧЕСКОЙ СЦЕНЫ (§7.1 методики).

Из свободно доступного источника (OpenCV-семпл `vtest.avi` — стационарная камера,
пешеходный «плац», лицензия BSD-3) собирает один зацикленный клип ~60 с с заданным
профилем активности «тишина → событие → пик → спад» и пишет паспорт клипа
(`canonical_scene.json`) для воспроизводимости.

Активность каждого кадра оценивается по доле «переднего плана» (BackgroundSubtractorMOG2,
только OpenCV, без ML). Для каждой фазы выбирается непрерывное окно источника, чьё среднее
значение активности ближе всего к целевому уровню; окно ресемплируется в нужную длину,
кадр приводится к 640×480. Никаких внешних утилит (ffmpeg) не требуется.

Запуск:
    python host/prepare_canonical_clip.py
    python host/prepare_canonical_clip.py --source path/to/your.mp4   # свой источник (напр. VIRAT/запись кампуса)

Результат:
    assets/canonical_scene.mp4   — клип для OBS/прямого стрима (camera_bridge --video)
    assets/canonical_scene.json  — паспорт (источник, лицензия, хеш, таймлайн, активность)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

# Источник по умолчанию: семпл OpenCV (стационарная камера, пешеходы), лицензия BSD-3-Clause.
DEFAULT_SOURCE_URL = (
    "https://raw.githubusercontent.com/opencv/opencv/4.x/samples/data/vtest.avi"
)
DEFAULT_SOURCE_NAME = "source_vtest.avi"
DEFAULT_SOURCE_LICENSE = "BSD-3-Clause (OpenCV sample data: samples/data/vtest.avi)"
DEFAULT_SOURCE_SCENE = "стационарная камера, пешеходный плац (класс COCO person)"

OUT_W, OUT_H = 640, 480
OUT_FPS = 8


@dataclass
class Phase:
    name: str
    seconds: int
    # целевой уровень активности (перцентиль 0..1): 0 — самый тихий кадр, 1 — самый активный
    target_level: float
    note: str


# Таймлайн §7.1.4 (всего 60 с при 8 fps = 480 кадров)
TIMELINE = [
    Phase("idle", 15, 0.05, "0–15 c: тишина, 0–1 объект — выгода M5/M3"),
    Phase("event", 20, 0.55, "15–35 c: событие, 3–6 объектов — нагрузка M1/M2, работа M4"),
    Phase("peak", 10, 0.95, "35–45 c: пик, плотно — стресс канала на P3–P4"),
    Phase("decay", 15, 0.15, "45–60 c: спад, возврат к тишине — событийность"),
]


def download_source(url: str, dst: Path) -> None:
    if dst.is_file() and dst.stat().st_size > 0:
        print(f"[clip] источник уже скачан: {dst} ({dst.stat().st_size} B)")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    print(f"[clip] скачиваю источник: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r, dst.open("wb") as f:
        f.write(r.read())
    print(f"[clip] сохранено: {dst} ({dst.stat().st_size} B)")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_activity(path: Path) -> tuple[list[float], float, int, tuple[int, int]]:
    """Доля переднего плана на кадр (0..1) + fps, число кадров, разрешение источника."""
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        print(f"[clip] не удалось открыть источник: {path}", file=sys.stderr)
        raise SystemExit(1)
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    sub = cv2.createBackgroundSubtractorMOG2(history=200, varThreshold=25, detectShadows=False)
    scores: list[float] = []
    w = h = 0
    while True:
        ok, frame = cap.read()
        if not ok or frame is None:
            break
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (160, 120))
        fg = sub.apply(small)
        scores.append(float((fg > 0).mean()))
    cap.release()
    # сгладим и отбросим первые кадры прогрева вычитателя фона
    warm = min(30, len(scores) // 10)
    for i in range(warm):
        scores[i] = scores[warm] if warm < len(scores) else 0.0
    return scores, src_fps, len(scores), (w, h)


def pick_window(scores: list[float], win_len: int, target_level: float) -> tuple[int, float]:
    """Стартовый индекс непрерывного окна длины win_len, чья средняя активность
    ближе всего к целевому перцентилю target_level."""
    n = len(scores)
    win_len = max(1, min(win_len, n))
    arr = np.asarray(scores, dtype=np.float64)
    lo, hi = float(arr.min()), float(arr.max())
    target = lo + (hi - lo) * target_level
    # скользящее среднее
    csum = np.concatenate(([0.0], np.cumsum(arr)))
    best_i, best_d, best_mean = 0, float("inf"), 0.0
    for i in range(0, n - win_len + 1):
        mean = (csum[i + win_len] - csum[i]) / win_len
        d = abs(mean - target)
        if d < best_d:
            best_i, best_d, best_mean = i, d, mean
    return best_i, best_mean


def read_window(path: Path, start: int, length: int) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    frames: list[np.ndarray] = []
    for _ in range(length):
        ok, frame = cap.read()
        if not ok or frame is None:
            break
        frames.append(frame)
    cap.release()
    return frames


def resample(frames: list[np.ndarray], out_n: int) -> list[np.ndarray]:
    if not frames:
        return []
    src_n = len(frames)
    out = []
    for k in range(out_n):
        idx = round(k * (src_n - 1) / max(1, out_n - 1))
        out.append(frames[idx])
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description="Сборка канонической сцены (§7.1)")
    ap.add_argument("--source", help="путь к своему источнику (mp4/avi); иначе качается vtest.avi")
    ap.add_argument("--source-url", default=DEFAULT_SOURCE_URL)
    ap.add_argument("--out", default=str(ASSETS / "canonical_scene.mp4"))
    ap.add_argument("--license", default=DEFAULT_SOURCE_LICENSE)
    ap.add_argument("--scene", default=DEFAULT_SOURCE_SCENE)
    args = ap.parse_args()

    ASSETS.mkdir(parents=True, exist_ok=True)

    if args.source:
        src_path = Path(args.source)
        src_url = None
        if not src_path.is_file():
            print(f"[clip] источник не найден: {src_path}", file=sys.stderr)
            raise SystemExit(1)
    else:
        src_path = ASSETS / DEFAULT_SOURCE_NAME
        src_url = args.source_url
        download_source(src_url, src_path)

    print("[clip] оценка активности источника…")
    scores, src_fps, n_src, (sw, sh) = compute_activity(src_path)
    print(f"[clip] источник: {n_src} кадров @ {src_fps:.1f} fps, {sw}x{sh}")

    out_path = Path(args.out)
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(str(out_path), fourcc, OUT_FPS, (OUT_W, OUT_H))
    if not writer.isOpened():
        print("[clip] не удалось открыть VideoWriter (mp4v)", file=sys.stderr)
        raise SystemExit(1)

    phases_meta = []
    total_out = 0
    for ph in TIMELINE:
        win_src_len = int(ph.seconds * src_fps)
        start, mean_act = pick_window(scores, win_src_len, ph.target_level)
        frames = read_window(src_path, start, win_src_len)
        out_n = ph.seconds * OUT_FPS
        sampled = resample(frames, out_n)
        for fr in sampled:
            writer.write(cv2.resize(fr, (OUT_W, OUT_H)))
        total_out += len(sampled)
        t0 = sum(p["seconds"] for p in phases_meta)
        phases_meta.append(
            {
                "name": ph.name,
                "t_start_s": t0,
                "seconds": ph.seconds,
                "out_frames": len(sampled),
                "source_window": {"start_frame": start, "length_frames": win_src_len},
                "target_level": ph.target_level,
                "measured_activity_mean": round(mean_act, 4),
                "note": ph.note,
            }
        )
        print(
            f"[clip] фаза {ph.name:5} | окно [{start}:{start+win_src_len}] "
            f"акт={mean_act:.3f} (цель {ph.target_level}) → {len(sampled)} кадров"
        )
    writer.release()

    passport = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "generator": "host/prepare_canonical_clip.py",
        "methodology_ref": "§7.1 Каноническая сцена",
        "output": {
            "path": str(out_path.relative_to(ROOT)) if out_path.is_relative_to(ROOT) else str(out_path),
            "width": OUT_W,
            "height": OUT_H,
            "fps": OUT_FPS,
            "total_frames": total_out,
            "duration_s": round(total_out / OUT_FPS, 2),
            "sha256": sha256(out_path),
        },
        "source": {
            "path": str(src_path.relative_to(ROOT)) if src_path.is_relative_to(ROOT) else str(src_path),
            "url": src_url,
            "license": args.license,
            "scene": args.scene,
            "fps": round(src_fps, 2),
            "frames": n_src,
            "resolution": [sw, sh],
            "sha256": sha256(src_path),
        },
        "timeline": phases_meta,
        "capture_params": {"jpeg_quality": 80, "target_capture_fps": OUT_FPS},
    }
    passport_path = out_path.with_suffix(".json")
    passport_path.write_text(json.dumps(passport, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"\n[clip] ГОТОВО: {out_path}")
    print(f"[clip] паспорт: {passport_path}")
    print(f"[clip] длительность {passport['output']['duration_s']} c, {total_out} кадров @ {OUT_FPS} fps")
    print("[clip] стрим в конвейер:  python host/camera_bridge.py --video assets/canonical_scene.mp4 --loop")


if __name__ == "__main__":
    main()
