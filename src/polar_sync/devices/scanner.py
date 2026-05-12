"""
BLE device scanner — discovers nearby Polar H10 devices.

Uses bleak to scan for BLE peripherals advertising Polar service UUIDs.
Runs in a background thread to avoid blocking the UI.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from dataclasses import dataclass

from PyQt6.QtCore import QObject, pyqtSignal

_logger = logging.getLogger("polar_sync.devices.scanner")


# Polar Electro Oy service UUID
POLAR_SERVICE_UUID = "0000feeb-0000-1000-8000-00805f9b34fb"


@dataclass
class ScannedDevice:
    """A discovered BLE device."""
    name: str
    mac: str
    rssi: int
    is_polar: bool


class DeviceScanner(QObject):
    """
    Scans for nearby Polar BLE devices.

    Signals
    -------
    scan_started : ()
    scan_finished : (list[ScannedDevice],) — discovered devices
    scan_error : (str,) — error message
    """

    scan_started = pyqtSignal()
    scan_finished = pyqtSignal(list)  # list[ScannedDevice]
    scan_error = pyqtSignal(str)

    def __init__(self, timeout: float = 10.0):
        super().__init__()
        self._timeout = timeout
        self._running = False
        self._thread: threading.Thread | None = None

    @property
    def is_scanning(self) -> bool:
        return self._running

    def start_scan(self) -> None:
        """Start BLE scan in background thread."""
        if self._running:
            return
        self._running = True
        self.scan_started.emit()
        self._thread = threading.Thread(
            target=self._scan_worker, name="ble-scanner", daemon=True
        )
        self._thread.start()

    def _scan_worker(self) -> None:
        """Run BLE scan in a new event loop."""
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            devices = loop.run_until_complete(self._do_scan())
            self.scan_finished.emit(devices)
        except Exception as e:
            self.scan_error.emit(str(e))
        finally:
            self._running = False

    async def _do_scan(self) -> list[ScannedDevice]:
        """Perform the actual BLE scan."""
        from bleak import BleakScanner

        found: list[ScannedDevice] = []
        devices = await BleakScanner.discover(timeout=self._timeout, return_adv=True)

        for addr, (ble_dev, adv_data) in devices.items():
            name = adv_data.local_name or ble_dev.name or "Unknown"
            rssi = adv_data.rssi if adv_data.rssi else -999

            # Check if it's a Polar device (by name or service UUID)
            is_polar = False
            if adv_data.service_uuids:
                for uuid in adv_data.service_uuids:
                    if uuid.lower() == POLAR_SERVICE_UUID.lower():
                        is_polar = True
                        break
            if not is_polar and "polar" in name.lower():
                is_polar = True

            if is_polar:
                found.append(ScannedDevice(
                    name=name,
                    mac=addr,
                    rssi=rssi,
                    is_polar=True,
                ))

        # Sort by RSSI (strongest signal first)
        found.sort(key=lambda d: d.rssi, reverse=True)
        return found
