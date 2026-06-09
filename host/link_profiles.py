"""
Профили uplink P0–P6 (§7 методики).

На Windows трафик к 127.0.0.1 не проходит через `tc netem`, поэтому для автоматических
прогонов B0 / edge_uplink_client используется **модель канала** с теми же параметрами
(полоса, задержка, джиттер, потери). На устройстве «Аврора» — `host/netem_emulator.sh`.

P5: фон P3 + обрыв uplink 15 с (20–35 с); P6: фон P3 + обрыв 5 с (20–25 с).
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class LinkProfile:
    code: str
    rate_bps: int | None  # None = без ограничения полосы
    delay_ms: float
    jitter_ms: float
    loss: float  # 0..1
    note: str = ""
    outage_start_sec: float = -1.0
    outage_end_sec: float = -1.0

    def transmit_seconds(self, num_bytes: int) -> float:
        if not self.rate_bps or self.rate_bps <= 0:
            return 0.0
        return (num_bytes * 8) / self.rate_bps

    def sample_delay_seconds(self) -> float:
        j = self.jitter_ms
        d = self.delay_ms + random.uniform(-j, j) if j > 0 else self.delay_ms
        return max(0.0, d) / 1000.0

    def maybe_drop(self, elapsed_sec: float = 0.0) -> bool:
        if self.outage_start_sec >= 0 and self.outage_end_sec > self.outage_start_sec:
            if self.outage_start_sec <= elapsed_sec < self.outage_end_sec:
                return True
        return self.loss > 0 and random.random() < self.loss


PROFILES: dict[str, LinkProfile | None] = {
    "P0": None,
    "P1": LinkProfile("P1", 50_000_000, 20, 0, 0.0, "хороший канал"),
    "P2": LinkProfile("P2", 5_000_000, 80, 20, 0.005, "перегрузка"),
    "P3": LinkProfile("P3", 1_000_000, 150, 40, 0.01, "удалённость"),
    "P4": LinkProfile("P4", 256_000, 300, 80, 0.03, "промышленные помехи"),
    "P5": LinkProfile(
        "P5",
        1_000_000,
        150,
        40,
        0.01,
        "обрыв uplink 15 с (фон P3)",
        20.0,
        35.0,
    ),
    "P6": LinkProfile(
        "P6",
        1_000_000,
        150,
        40,
        0.01,
        "обрыв uplink 5 с (фон P3)",
        20.0,
        25.0,
    ),
}


class LinkDropError(Exception):
    """Имитация потери пакета на uplink."""


def get_profile(code: str) -> LinkProfile | None:
    key = code.upper()
    if key not in PROFILES:
        raise KeyError(f"Неизвестный профиль: {code}. Доступны: {', '.join(PROFILES)}")
    return PROFILES[key]


def simulate_uplink(profile: LinkProfile | None, payload_bytes: int, elapsed_sec: float = 0.0) -> None:
    """Задержка перед отправкой uplink-пакета."""
    if profile is None:
        return
    if profile.maybe_drop(elapsed_sec):
        raise LinkDropError(f"профиль {profile.code}: потеря пакета ({profile.loss * 100:.1f}%)")
    time.sleep(profile.transmit_seconds(payload_bytes) + profile.sample_delay_seconds())


def simulate_downlink(profile: LinkProfile | None, payload_bytes: int) -> None:
    """Задержка после приёма ответа (симметричный канал)."""
    if profile is None:
        return
    time.sleep(profile.sample_delay_seconds() + profile.transmit_seconds(payload_bytes) * 0.5)
