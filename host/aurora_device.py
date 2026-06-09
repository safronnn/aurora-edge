"""
Запуск edge-прогонов на устройстве «Аврора» (эмулятор).

  OBS/клип → camera_bridge:9100 → ru.petrsu.auroraedge --benchmark → central_server:9200
  Источник: камера/OBS или каноническая сцена §7.1 (--video assets/canonical_scene.mp4).
  Ограничение канала: `--link-profile` в приложении (ПО-модель; tc netem на эмуляторе
  недоступен) либо netem_emulator.sh на устройстве с ядром, где включён NET_SCH_NETEM.

B0 по методике идёт без «Авроры» (cloud_client на хосте).
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = Path(__file__).resolve().parent
NETEM_SH = HOST / "netem_emulator.sh"
SSH_KEY = Path(r"C:\AuroraOS\vmshare\ssh\private_keys\sdk")
SSH_HOST = "defaultuser@127.0.0.1"
SSH_PORT = "2223"
BENCH_BIN = "/usr/bin/ru.petrsu.auroraedge"
CAMERA_HOST = "10.0.2.2"
CAMERA_PORT = 9100
SERVER_URL = "http://10.0.2.2:9200/api/result"


def _ssh(cmd: str, timeout: float = 120.0) -> tuple[int, str]:
    if not SSH_KEY.is_file():
        return 1, f"SSH key not found: {SSH_KEY}"
    r = subprocess.run(
        [
            "ssh",
            "-i",
            str(SSH_KEY),
            "-p",
            SSH_PORT,
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "ConnectTimeout=8",
            SSH_HOST,
            cmd,
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    out = (r.stdout or "") + (r.stderr or "")
    return r.returncode, out.strip()


def emulator_available() -> bool:
    code, _ = _ssh("echo ok", timeout=10.0)
    return code == 0


def bench_available() -> bool:
    code, out = _ssh(f"test -x {BENCH_BIN} && {BENCH_BIN} --benchmark --help 2>&1 | head -1", timeout=20.0)
    return code == 0 and "benchmark" in out.lower() or code == 0


def scp_netem() -> bool:
    if not NETEM_SH.is_file() or not SSH_KEY.is_file():
        return False
    r = subprocess.run(
        [
            "scp",
            "-i",
            str(SSH_KEY),
            "-P",
            SSH_PORT,
            "-o",
            "StrictHostKeyChecking=no",
            str(NETEM_SH),
            f"{SSH_HOST}:/home/defaultuser/netem_emulator.sh",
        ],
        capture_output=True,
        check=False,
    )
    return r.returncode == 0


def apply_netem(profile: str) -> bool:
    """Пробует tc netem; на эмуляторе часто недоступен — тогда False."""
    prof = profile.upper()
    if prof == "P0":
        scp_netem()
        code, out = _ssh(f"sudo sh /home/defaultuser/netem_emulator.sh P0")
        if out:
            print(out)
        return True
    scp_netem()
    code, out = _ssh(f"sudo sh /home/defaultuser/netem_emulator.sh {prof}")
    if out:
        print(out)
    if code != 0:
        print(f"[aurora] WARN: tc netem недоступен на устройстве, профиль {prof} -> --link-profile")
        apply_netem("P0")
        return False
    return True


def run_edge_mode(
    mode: str,
    profile: str,
    secs: float = 60.0,
    warmup: float = 5.0,
) -> tuple[int, str]:
    """Профиль P0–P6: netem (если есть) + --link-profile в bench на «Авроре»."""
    prof = profile.upper()
    netem_ok = apply_netem(prof) if prof != "P0" else True

    cmd = (
        f"{BENCH_BIN} --benchmark "
        f"--mode {mode} "
        f"--secs {secs} "
        f"--warmup {warmup} "
        f"--link-profile {prof} "
        f"--camera-host {CAMERA_HOST} "
        f"--camera-port {CAMERA_PORT} "
        f"--server-url {SERVER_URL}"
    )
    tag = "netem+sw" if netem_ok else "sw"
    print(f"[aurora] {mode} @ {prof} ({secs}s, {tag})…")
    code, out = _ssh(cmd, timeout=secs + warmup + 120.0)
    if out:
        print(out)
    apply_netem("P0")
    return code, out


def ensure_ready() -> None:
    if not emulator_available():
        raise RuntimeError(
            "Эмулятор «Аврora» недоступен по SSH (127.0.0.1:2223). "
            "Запустите Aurora SDK emulator и установите RPM ru.petrsu.auroraedge."
        )


def bridge_port_open(port: int = CAMERA_PORT) -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


def start_camera_bridge(
    camera: int = 0, fps: float = 8.0, video: str | None = None, loop: bool = False
) -> subprocess.Popen | None:
    """Запускает мост или возвращает None, если порт уже слушается.

    Если задан `video` (каноническая сцена §7.1) — мост стримит файл, иначе камеру/OBS."""
    if bridge_port_open(CAMERA_PORT):
        print(f"[aurora] camera_bridge уже на :{CAMERA_PORT}, переиспользуем")
        return None
    from server_util import wait_port_free

    wait_port_free(CAMERA_PORT)
    cmd = [
        sys.executable,
        str(HOST / "camera_bridge.py"),
        "--host",
        "0.0.0.0",
        "--port",
        str(CAMERA_PORT),
        "--fps",
        str(fps),
    ]
    if video:
        cmd += ["--video", video]
        if loop:
            cmd.append("--loop")
    else:
        cmd += ["--camera", str(camera)]
    return subprocess.Popen(cmd, cwd=str(ROOT))


def stop_process(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
