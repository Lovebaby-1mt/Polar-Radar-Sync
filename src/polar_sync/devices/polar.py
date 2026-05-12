"""
Single Polar H10 BLE collector.

Each instance manages one BLE device via ``bleak`` (wrapped by ``polar_python``).
Runs its own ``asyncio`` event loop in a dedicated thread so the main/UI thread
is never blocked.

Thread architecture::

    MainThread ──► PolarCollector thread (asyncio loop)
                       ├─ connect / disconnect
                       ├─ start_ecg_stream
                       └─ start_hr_stream

Data flows from BLE callbacks → thread-safe deque → SignalBuffer.
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Optional, Callable

from polar_sync.signal.buffer import SignalBuffer


class PolarCollector:
    """
    One Polar H10 device.

    Parameters
    ----------
    name : str
        Human-readable name, e.g. ``"Device_01_Chest"``.
    mac : str
        BLE MAC address.
    ecg_sample_rate : int
        ECG sample rate (default 130 Hz).
    ecg_resolution : int
        ECG ADC resolution in bits.
    auto_reconnect : bool
        Whether to retry on connection failure.
    max_reconnect : int
        Max connection attempts.
    reconnect_delay : float
        Seconds between retries.
    """

    def __init__(
        self,
        name: str,
        mac: str,
        ecg_sample_rate: int = 130,
        ecg_resolution: int = 14,
        auto_reconnect: bool = True,
        max_reconnect: int = 5,
        reconnect_delay: float = 3.0,
    ):
        self.name = name
        self.mac = mac
        self._ecg_sr = ecg_sample_rate
        self._ecg_res = ecg_resolution
        self._auto_reconnect = auto_reconnect
        self._max_reconnect = max_reconnect
        self._reconnect_delay = reconnect_delay

        self.buffer = SignalBuffer(display_maxlen=ecg_sample_rate * 10)
        self.connected = False
        self.streaming = False

        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._device = None  # polar_python.PolarDevice
        self._running = False
        self._log_fn: Callable[[str], None] = print

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start_loop(self) -> None:
        """Start the background asyncio thread."""
        self._running = True
        self._thread = threading.Thread(
            target=self._run_loop, name=f"polar-{self.name}", daemon=True
        )
        self._thread.start()
        # Wait until the loop is ready
        t0 = time.time()
        while self._loop is None and time.time() - t0 < 3:
            time.sleep(0.01)

    def stop_loop(self) -> None:
        """Stop the background thread."""
        self._running = False
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread:
            self._thread.join(timeout=5)

    def _run_loop(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------

    def connect(self, log_fn: Callable[[str], None] | None = None) -> bool:
        """
        Connect to the Polar device (blocking, with retries).

        Returns True on success.
        """
        self._log_fn = log_fn or print
        if not self._loop:
            return False

        fut = asyncio.run_coroutine_threadsafe(
            self._do_connect(), self._loop
        )
        try:
            return fut.result(timeout=60)
        except Exception as e:
            self._log_fn(f"[{self.name}] Connect error: {e}")
            return False

    async def _do_connect(self) -> bool:
        from polar_python import PolarDevice

        attempts = self._max_reconnect if self._auto_reconnect else 1
        for i in range(1, attempts + 1):
            try:
                self._log_fn(f"[{self.name}] Connecting {self.mac} ({i}/{attempts})...")
                dev = PolarDevice(self.mac)
                await asyncio.wait_for(dev.connect(), timeout=30)
                self._device = dev
                self.connected = True
                self._log_fn(f"[{self.name}] Connected")
                return True
            except Exception as e:
                self._log_fn(f"[{self.name}] Attempt {i} failed: {e}")
                self._device = None
                if i < attempts:
                    await asyncio.sleep(self._reconnect_delay)
        self._log_fn(f"[{self.name}] All attempts failed")
        return False

    def disconnect(self) -> None:
        if not self._loop or not self._device:
            return

        async def _dc():
            try:
                await self._device.disconnect()
            except Exception:
                pass

        fut = asyncio.run_coroutine_threadsafe(_dc(), self._loop)
        try:
            fut.result(timeout=10)
        except Exception:
            pass
        self.connected = False
        self.streaming = False
        self._device = None

    # ------------------------------------------------------------------
    # Streaming
    # ------------------------------------------------------------------

    def start_streams(self, log_fn: Callable[[str], None] | None = None) -> None:
        """Start ECG + HR streams."""
        self._log_fn = log_fn or print
        if not self._loop or not self.connected:
            return

        # HR first (keep-alive)
        fut = asyncio.run_coroutine_threadsafe(
            self._do_start_hr(), self._loop
        )
        try:
            fut.result(timeout=15)
            self._log_fn(f"[{self.name}] HR stream OK")
        except Exception as e:
            self._log_fn(f"[{self.name}] HR error: {e}")

        # ECG
        fut = asyncio.run_coroutine_threadsafe(
            self._do_start_ecg(), self._loop
        )
        try:
            fut.result(timeout=15)
            self.streaming = True
            self._log_fn(f"[{self.name}] ECG stream OK ({self._ecg_sr} Hz)")
        except Exception as e:
            self._log_fn(f"[{self.name}] ECG error: {e}")

    async def _do_start_hr(self):
        await self._device.start_hr_stream(self._hr_cb)

    async def _do_start_ecg(self):
        await self._device.start_ecg_stream(
            self._ecg_cb,
            sample_rate=self._ecg_sr,
            resolution=self._ecg_res,
        )

    def stop_streams(self) -> None:
        if not self._loop or not self._device:
            return

        async def _stop():
            try:
                await self._device.stop_ecg_stream()
            except Exception:
                pass
            try:
                await self._device.stop_hr_stream()
            except Exception:
                pass

        fut = asyncio.run_coroutine_threadsafe(_stop(), self._loop)
        try:
            fut.result(timeout=10)
        except Exception:
            pass
        self.streaming = False

    # ------------------------------------------------------------------
    # BLE callbacks (run in asyncio thread)
    # ------------------------------------------------------------------

    def _ecg_cb(self, data) -> None:
        """ECG data callback from polar_python."""
        try:
            ts = time.perf_counter()
            samples = [float(v) for v in data.data]
            self.buffer.push_ecg(ts, samples)
        except Exception:
            pass

    def _hr_cb(self, data) -> None:
        """HR data callback from polar_python."""
        try:
            bpm = float(data.heartrate)
            rris = (
                list(data.rr_intervals)
                if hasattr(data, "rr_intervals") and data.rr_intervals
                else []
            )
            self.buffer.push_hr(time.perf_counter(), bpm, rris)
        except Exception:
            pass


# ==========================================================================
# DeviceManager — orchestrates multiple PolarCollector instances
# ==========================================================================


class DeviceManager:
    """
    Manages multiple PolarCollector instances.

    Devices can be added/connected/disconnected independently.
    No longer requires all devices to be defined upfront in config.
    """

    def __init__(self, cfg: dict):
        polar_cfg = cfg.get("polar", {})
        self._ecg_sr = polar_cfg.get("ecg_sample_rate", 130)
        self._ecg_res = polar_cfg.get("ecg_resolution", 14)
        self._auto_reconnect = polar_cfg.get("auto_reconnect", True)
        self._max_reconnect = polar_cfg.get("max_reconnect", 5)
        self._reconnect_delay = polar_cfg.get("reconnect_delay", 3.0)

        self.collectors: dict[str, PolarCollector] = {}  # mac → collector

    @property
    def device_names(self) -> list[str]:
        return [c.name for c in self.collectors.values()]

    @property
    def all_buffers(self) -> dict[str, "SignalBuffer"]:
        return {c.name: c.buffer for c in self.collectors.values()}

    def get_by_mac(self, mac: str) -> PolarCollector | None:
        return self.collectors.get(mac)

    def get_by_name(self, name: str) -> PolarCollector | None:
        for c in self.collectors.values():
            if c.name == name:
                return c
        return None

    # ------------------------------------------------------------------
    # Dynamic device management
    # ------------------------------------------------------------------

    def add_device(self, mac: str, name: str) -> PolarCollector:
        """Add a new device (or return existing)."""
        if mac in self.collectors:
            return self.collectors[mac]
        c = PolarCollector(
            name=name, mac=mac,
            ecg_sample_rate=self._ecg_sr,
            ecg_resolution=self._ecg_res,
            auto_reconnect=self._auto_reconnect,
            max_reconnect=self._max_reconnect,
            reconnect_delay=self._reconnect_delay,
        )
        self.collectors[mac] = c
        return c

    def remove_device(self, mac: str) -> None:
        """Remove and cleanup a device."""
        c = self.collectors.pop(mac, None)
        if c:
            c.stop_streams()
            c.disconnect()
            c.stop_loop()

    # ------------------------------------------------------------------
    # Per-device operations
    # ------------------------------------------------------------------

    def connect_device(self, mac: str, log_fn=None) -> bool:
        """Connect a single device by MAC."""
        c = self.collectors.get(mac)
        if not c:
            return False
        if not c.connected:
            c.start_loop()
        return c.connect(log_fn)

    def start_device_streams(self, mac: str, log_fn=None) -> bool:
        """Start ECG + HR streams for one device."""
        c = self.collectors.get(mac)
        if not c or not c.connected:
            return False
        c.start_streams(log_fn)
        return c.streaming

    def stop_device(self, mac: str) -> None:
        """Stop streams and disconnect a single device."""
        c = self.collectors.get(mac)
        if c:
            c.stop_streams()
            c.disconnect()

    def is_device_connected(self, mac: str) -> bool:
        c = self.collectors.get(mac)
        return c.connected if c else False

    def is_device_streaming(self, mac: str) -> bool:
        c = self.collectors.get(mac)
        return c.streaming if c else False

    # ------------------------------------------------------------------
    # Bulk operations (for shutdown)
    # ------------------------------------------------------------------

    def stop_all(self) -> None:
        for c in self.collectors.values():
            c.stop_streams()
            c.disconnect()
            c.stop_loop()
        self.collectors.clear()
