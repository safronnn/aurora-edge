"""Освобождение порта central_server (Windows)."""

from __future__ import annotations

import subprocess
import sys


def free_port(port: int = 9200) -> None:
    if sys.platform != "win32":
        return
    ps = (
        f"Get-NetTCPConnection -LocalPort {port} -ErrorAction SilentlyContinue | "
        f"ForEach-Object {{ Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }}"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps],
        capture_output=True,
        check=False,
    )


def wait_port_free(port: int = 9200, timeout: float = 10.0) -> bool:
    import time
    import urllib.request

    free_port(port)
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stats", timeout=1):
                time.sleep(0.3)
        except Exception:
            return True
    return False


def flush_server_csv(port: int = 9200) -> None:
    """Сохранить CSV без остановки сервера (POST /api/save)."""
    import urllib.request

    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/save",
            method="POST",
            data=b"",
        )
        with urllib.request.urlopen(req, timeout=10):
            pass
    except Exception:
        pass
