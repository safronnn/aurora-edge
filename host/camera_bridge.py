"""
Мост «IP-камера предприятия» → узел «Аврора» (локальная сеть).

Читает OBS Virtual Camera, любую камеру ИЛИ видеофайл (--video, каноническая сцена §7.1)
и раздаёт JPEG-кадры по TCP с префиксом длины: [4 байта BE][JPEG]. Протокол совпадает с
FrameReceiver в приложении. Для воспроизводимых прогонов используйте готовый клип:
    python host/camera_bridge.py --video assets/canonical_scene.mp4 --loop

Сценарий 1: камера ──(локально, широкий канал)──► узел «Аврора».
Uplink «Аврора → центр» — отдельно (ResultSender → central_server).
"""

from __future__ import annotations

import argparse
import asyncio
import struct
import sys
import time
from pathlib import Path

import cv2

FRAME_HEADER = struct.Struct(">I")  # big-endian uint32 length


def probe_camera(index: int, backend: int) -> bool:
    cap = cv2.VideoCapture(index, backend)
    if not cap.isOpened():
        return False
    ok, frame = cap.read()
    cap.release()
    return ok and frame is not None


def list_cameras(max_index: int, backend: int) -> None:
    print(f"Индекс | открывается (backend={backend})")
    for i in range(max_index + 1):
        ok = probe_camera(i, backend)
        print(f"  {i:3}  | {'да' if ok else 'нет'}")


async def handle_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    frame_queue: asyncio.Queue,
) -> None:
    peer = writer.get_extra_info("peername")
    print(f"[bridge] клиент подключился: {peer}")
    try:
        while True:
            jpeg: bytes = await frame_queue.get()
            if jpeg is None:
                break
            writer.write(FRAME_HEADER.pack(len(jpeg)))
            writer.write(jpeg)
            await writer.drain()
    except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError, asyncio.CancelledError):
        pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        print(f"[bridge] клиент отключился: {peer}")


async def capture_loop(
    source: int | str,
    backend: int,
    jpeg_quality: int,
    target_fps: float,
    frame_queue: asyncio.Queue,
    loop_video: bool = False,
) -> None:
    is_file = isinstance(source, str)
    cap = cv2.VideoCapture(source) if is_file else cv2.VideoCapture(source, backend)
    if not cap.isOpened():
        what = f"видеофайл {source}" if is_file else f"камеру index={source}"
        print(f"Не удалось открыть {what}", file=sys.stderr)
        raise SystemExit(1)

    encode_params = [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality]
    interval = 1.0 / target_fps if target_fps > 0 else 0.0
    n = 0

    try:
        while True:
            t0 = time.perf_counter()
            ok, frame = cap.read()
            if not ok or frame is None:
                if is_file and loop_video:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)  # зациклить клип канонической сцены
                    continue
                await asyncio.sleep(0.05)
                continue
            ok_buf, buf = cv2.imencode(".jpg", frame, encode_params)
            if not ok_buf:
                continue
            jpeg = buf.tobytes()
            # если нет подписчиков — кадр отбрасываем (очередь 1)
            if frame_queue.full():
                try:
                    frame_queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            await frame_queue.put(jpeg)
            n += 1
            if n % 30 == 0:
                print(f"[bridge] захвачено кадров: {n}, последний JPEG: {len(jpeg)} B")
            if interval > 0:
                spent = time.perf_counter() - t0
                slack = interval - spent
                if slack > 0:
                    await asyncio.sleep(slack)
    finally:
        cap.release()
        await frame_queue.put(None)


async def run_server(
    host: str,
    port: int,
    source: int | str,
    backend: int,
    jpeg_quality: int,
    target_fps: float,
    loop_video: bool = False,
) -> None:
    frame_queue: asyncio.Queue = asyncio.Queue(maxsize=2)
    clients: set[asyncio.Task] = set()

    async def on_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.create_task(handle_client(reader, writer, frame_queue))
        clients.add(task)
        task.add_done_callback(clients.discard)
        await task

    server = await asyncio.start_server(on_client, host, port)
    addr = ", ".join(str(s.getsockname()) for s in server.sockets or [])
    print(f"[bridge] TCP {addr} — ожидание узла «Аврора»")
    src_desc = f"видео {source} (loop={loop_video})" if isinstance(source, str) else f"камера index={source}"
    print(f"[bridge] источник: {src_desc}, fps={target_fps}, jpeg_q={jpeg_quality}")

    capture_task = asyncio.create_task(
        capture_loop(source, backend, jpeg_quality, target_fps, frame_queue, loop_video)
    )

    async with server:
        try:
            await asyncio.gather(server.serve_forever(), capture_task)
        except asyncio.CancelledError:
            pass
        finally:
            capture_task.cancel()


def main() -> None:
    parser = argparse.ArgumentParser(description="OBS → TCP JPEG (мост камеры для узла «Аврора»)")
    parser.add_argument("--host", default="0.0.0.0", help="Адрес прослушивания (0.0.0.0 для эмулятора)")
    parser.add_argument("--port", type=int, default=9100, help="TCP-порт раздачи кадров")
    parser.add_argument("--camera", type=int, default=0, help="Индекс OBS Virtual Camera")
    parser.add_argument(
        "--video",
        help="Путь к видеофайлу (каноническая сцена §7.1, напр. assets/canonical_scene.mp4); "
        "приоритетнее --camera",
    )
    parser.add_argument("--loop", action="store_true", help="Зацикливать видеофайл (для прогонов)")
    parser.add_argument(
        "--backend",
        default="dshow",
        choices=("dshow", "msmf", "default"),
        help="Бэкенд OpenCV (Windows)",
    )
    parser.add_argument("--jpeg-quality", type=int, default=80)
    parser.add_argument("--fps", type=float, default=8.0)
    parser.add_argument("--list-cameras", action="store_true")
    parser.add_argument("--max-camera-index", type=int, default=8)
    args = parser.parse_args()

    backend_cv = (
        cv2.CAP_DSHOW
        if args.backend == "dshow"
        else cv2.CAP_MSMF
        if args.backend == "msmf"
        else cv2.CAP_ANY
    )

    if args.list_cameras:
        list_cameras(args.max_camera_index, backend_cv)
        return

    source: int | str = args.video if args.video else args.camera
    loop_video = bool(args.video) and args.loop

    try:
        asyncio.run(
            run_server(
                args.host,
                args.port,
                source,
                backend_cv,
                max(1, min(100, args.jpeg_quality)),
                max(0.1, args.fps),
                loop_video,
            )
        )
    except KeyboardInterrupt:
        print("\n[bridge] остановка")


if __name__ == "__main__":
    main()
