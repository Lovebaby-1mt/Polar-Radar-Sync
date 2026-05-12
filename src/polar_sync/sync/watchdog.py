"""
Connection health watchdog.

Monitors streaming devices for:
  - STALE: no data received within a timeout
  - DEGRADED: effective sample rate below configured minimum

Emits per-device health status changes via Qt signal.
"""

from __future__ import annotations

import logging

from PyQt6.QtCore import QObject, pyqtSignal

_logger = logging.getLogger("polar_sync.sync.watchdog")


class HealthLevel:
    GOOD = "good"
    DEGRADED = "degraded"
    STALE = "stale"


class DeviceHealth:
    """Per-device health snapshot."""

    __slots__ = ("effective_rate", "level", "mac", "message", "name")

    def __init__(self, mac: str, name: str, level: str, effective_rate: float, message: str):
        self.mac = mac
        self.name = name
        self.level = level
        self.effective_rate = effective_rate
        self.message = message


class ConnectionWatchdog(QObject):
    """
    Monitors device health during recording.

    Signals
    -------
    device_health_changed : (DeviceHealth,) — emitted when status changes
    """

    device_health_changed = pyqtSignal(object)

    def __init__(
        self,
        stale_timeout: float = 5.0,
        degraded_rate_min: float = 100.0,
    ):
        super().__init__()
        self._stale_timeout = stale_timeout
        self._degraded_rate_min = degraded_rate_min
        self._last_status: dict[str, str] = {}

    def check(self, mac: str, name: str, streaming: bool, effective_rate: float) -> DeviceHealth:
        """Check a single device and emit signal if status changed."""
        if not streaming:
            health = DeviceHealth(mac, name, HealthLevel.STALE, 0.0, "Not streaming")
        elif effective_rate < self._degraded_rate_min * 0.1:
            health = DeviceHealth(
                mac, name, HealthLevel.STALE, effective_rate,
                f"No data for >{self._stale_timeout:.0f}s (rate: {effective_rate:.0f} Hz)",
            )
        elif effective_rate < self._degraded_rate_min:
            health = DeviceHealth(
                mac, name, HealthLevel.DEGRADED, effective_rate,
                f"Low rate: {effective_rate:.0f} Hz (min: {self._degraded_rate_min:.0f})",
            )
        else:
            health = DeviceHealth(mac, name, HealthLevel.GOOD, effective_rate, "OK")

        prev = self._last_status.get(mac)
        if prev != health.level:
            self._last_status[mac] = health.level
            if health.level != HealthLevel.GOOD:
                _logger.warning("[%s] Health: %s → %s (%s)", name, prev, health.level, health.message)
            self.device_health_changed.emit(health)

        return health

    def reset(self) -> None:
        self._last_status.clear()
