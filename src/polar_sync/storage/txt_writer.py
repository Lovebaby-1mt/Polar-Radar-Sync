"""
Thread-safe TXT writer — outputs ECG + HR as text files.

Output format matches GroundTruth_Polar reference::

    output_dir/
    ├── ECG_2026.5.12_17.22.34.txt
    └── HR_2026.5.12_17.22.34.txt

HR format (identical to Polar SDK export)::

    # File: Heart Rate data
    # Collection Timestamp: 2026.5.12 17.22.34
    # Device Info: ID 0BD65E3E, Version 3.3.1
    # Application Version: 2.0.0
    # Columns:
    # 1. Heart Rate (beats per minute) (HR)
    # 2. RR interval (time between two beats) in milliseconds (RR)
    # 3. Measurement sample timestamps in milliseconds (MS)
    # 4. Skin Contact Status (0 = false, 1 = true) (SC)
    HR, RR, MS, SC
    0, 566, 566, 0
    105, 563, 1129, 1
    ...

ECG format::

    # File: ECG data
    # Collection Timestamp: 2026.5.12 17.22.34
    # Sample Rate: 130 Hz
    # Resolution: 14 bit
    # Columns:
    # 1. Timestamp in milliseconds (MS)
    # 2. ECG Voltage raw ADC (ECG)
    MS, ECG
    0, 1234
    7.69, 1235
    ...

Multi-device: adds device name prefix::

    output_dir/
    ├── Device_01_Chest_ECG_2026.5.12_17.22.34.txt
    ├── Device_01_Chest_HR_2026.5.12_17.22.34.txt
    ├── Device_02_ECG_2026.5.12_17.22.34.txt
    └── Device_02_HR_2026.5.12_17.22.34.txt
"""

from __future__ import annotations

import threading
import queue
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np


# ---------------------------------------------------------------------------
# Write commands
# ---------------------------------------------------------------------------

class _WriteCmd:
    pass


class _WriteECG(_WriteCmd):
    __slots__ = ("device", "timestamp", "samples")
    def __init__(self, device: str, timestamp: float, samples: list[float]):
        self.device = device
        self.timestamp = timestamp
        self.samples = samples


class _WriteHR(_WriteCmd):
    __slots__ = ("device", "timestamp", "bpm", "rris")
    def __init__(self, device: str, timestamp: float, bpm: float, rris: list[float]):
        self.device = device
        self.timestamp = timestamp
        self.bpm = bpm
        self.rris = rris


class _WriteEvent(_WriteCmd):
    __slots__ = ("event",)
    def __init__(self, event: str):
        self.event = event


class _Flush(_WriteCmd):
    pass


class _Close(_WriteCmd):
    pass


# ---------------------------------------------------------------------------
# TXT Writer
# ---------------------------------------------------------------------------

class TXTWriter:
    """
    Thread-safe TXT writer.

    Writes ECG and HR data to separate text files, matching the
    GroundTruth_Polar reference format.
    """

    def __init__(
        self,
        path_prefix: str | Path,
        devices: list[str],
        sample_rate: int = 130,
        ecg_resolution: int = 14,
        flush_interval: float = 2.0,
    ):
        """
        Args:
            path_prefix: Directory to write files in.
            devices: List of device names.
            sample_rate: ECG sample rate in Hz.
            ecg_resolution: ADC resolution in bits.
            flush_interval: How often to flush buffers to disk (seconds).
        """
        self._path_prefix = Path(path_prefix)
        self._devices = devices
        self._sample_rate = sample_rate
        self._ecg_resolution = ecg_resolution
        self._flush_interval = flush_interval
        self._multi_device = len(devices) > 1

        self._queue: queue.Queue[_WriteCmd | None] = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._log_fn = print
        self._t0 = 0.0

        # Per-device file handles + buffers
        self._ecg_files: dict[str, object] = {}
        self._hr_files: dict[str, object] = {}
        self._ecg_bufs: dict[str, list[str]] = {}
        self._hr_bufs: dict[str, list[str]] = {}
        self._ecg_counts: dict[str, int] = {}
        self._hr_counts: dict[str, int] = {}
        self._events: list[str] = []

        # Base timestamp for relative MS calculation
        self._base_ts: float = 0.0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self, log_fn=print) -> None:
        self._log_fn = log_fn
        self._path_prefix.mkdir(parents=True, exist_ok=True)
        self._t0 = time.perf_counter()
        self._base_ts = self._t0

        now = datetime.now()
        ts_str = f"{now.year}.{now.month}.{now.day}_{now.hour}.{now.minute:02d}.{now.second:02d}"
        ts_display = f"{now.year}.{now.month}.{now.day} {now.hour}.{now.minute:02d}.{now.second:02d}"

        for dev in self._devices:
            # File names
            if self._multi_device:
                ecg_name = f"{dev}_ECG_{ts_str}.txt"
                hr_name = f"{dev}_HR_{ts_str}.txt"
            else:
                ecg_name = f"ECG_{ts_str}.txt"
                hr_name = f"HR_{ts_str}.txt"

            ecg_path = self._path_prefix / ecg_name
            hr_path = self._path_prefix / hr_name

            # Open ECG file + write header
            f_ecg = open(ecg_path, "w", encoding="utf-8")
            f_ecg.write(f"# File: ECG data\n")
            f_ecg.write(f"# Collection Timestamp: {ts_display}\n")
            f_ecg.write(f"# Sample Rate: {self._sample_rate} Hz\n")
            f_ecg.write(f"# Resolution: {self._ecg_resolution} bit\n")
            f_ecg.write(f"# Device: {dev}\n")
            f_ecg.write(f"# Columns:\n")
            f_ecg.write(f"# 1. Timestamp in milliseconds (MS)\n")
            f_ecg.write(f"# 2. ECG Voltage raw ADC (ECG)\n")
            f_ecg.write(f"MS, ECG\n")
            self._ecg_files[dev] = f_ecg

            # Open HR file + write header (matching Polar SDK format)
            f_hr = open(hr_path, "w", encoding="utf-8")
            f_hr.write(f"# File: Heart Rate data\n")
            f_hr.write(f"# Collection Timestamp: {ts_display}\n")
            f_hr.write(f"# Device Info: {dev}\n")
            f_hr.write(f"# Application Version: 2.0.0\n")
            f_hr.write(f"# Columns:\n")
            f_hr.write(f"# 1. Heart Rate (beats per minute) (HR)\n")
            f_hr.write(f"# 2. RR interval (time between two beats) in milliseconds (RR)\n")
            f_hr.write(f"# 3. Measurement sample timestamps in milliseconds (MS)\n")
            f_hr.write(f"# 4. Skin Contact Status (0 = false, 1 = true) (SC)\n")
            f_hr.write(f"HR, RR, MS, SC\n")
            self._hr_files[dev] = f_hr

            # Init buffers
            self._ecg_bufs[dev] = []
            self._hr_bufs[dev] = []
            self._ecg_counts[dev] = 0
            self._hr_counts[dev] = 0

        # Start writer thread
        self._running = True
        self._thread = threading.Thread(
            target=self._writer_loop, name="txt-writer", daemon=True
        )
        self._thread.start()
        self._log_fn(f"[TXT] Opened {len(self._devices)} device file(s) in {self._path_prefix}")

    def stop(self) -> None:
        self._queue.put(_Close())
        if self._thread:
            self._thread.join(timeout=10)

    def queue_ecg(self, device: str, timestamp: float, samples: list[float]) -> None:
        self._queue.put(_WriteECG(device, timestamp, samples))

    def queue_hr(self, device: str, timestamp: float, bpm: float, rris: list[float]) -> None:
        self._queue.put(_WriteHR(device, timestamp, bpm, rris))

    def queue_event(self, event: str) -> None:
        self._events.append(event)

    def trigger_flush(self) -> None:
        self._queue.put(_Flush())

    # ------------------------------------------------------------------
    # Writer thread
    # ------------------------------------------------------------------

    def _writer_loop(self) -> None:
        last_flush = time.perf_counter()

        while self._running:
            try:
                cmd = self._queue.get(timeout=0.5)
            except queue.Empty:
                now = time.perf_counter()
                if now - last_flush >= self._flush_interval:
                    self._flush_to_disk()
                    last_flush = now
                continue

            if isinstance(cmd, _Close):
                self._flush_to_disk()
                self._close_files()
                self._running = False
                break
            elif isinstance(cmd, _Flush):
                self._flush_to_disk()
                last_flush = time.perf_counter()
            elif isinstance(cmd, _WriteECG):
                self._buffer_ecg(cmd)
            elif isinstance(cmd, _WriteHR):
                self._buffer_hr(cmd)
            elif isinstance(cmd, _WriteEvent):
                self._events.append(cmd.event)

    def _buffer_ecg(self, cmd: _WriteECG) -> None:
        buf = self._ecg_bufs.get(cmd.device)
        if buf is None:
            return
        # Convert perf_counter timestamp to relative milliseconds from base
        base_ms = (cmd.timestamp - self._base_ts) * 1000.0
        dt_ms = 1000.0 / self._sample_rate  # ms per sample
        n = len(cmd.samples)
        for i, s in enumerate(cmd.samples):
            ms = base_ms + i * dt_ms
            buf.append(f"{ms:.2f}, {int(s)}\n")
        self._ecg_counts[cmd.device] = self._ecg_counts.get(cmd.device, 0) + n

    def _buffer_hr(self, cmd: _WriteHR) -> None:
        buf = self._hr_bufs.get(cmd.device)
        if buf is None:
            return
        ms = (cmd.timestamp - self._base_ts) * 1000.0
        # RR intervals: take average if multiple, or first one
        rri = int(np.mean(cmd.rris)) if cmd.rris else 0
        # Skin contact: assume 1 if we got HR data
        sc = 1 if cmd.bpm > 0 else 0
        buf.append(f"{int(cmd.bpm)}, {rri}, {int(ms)}, {sc}\n")
        self._hr_counts[cmd.device] = self._hr_counts.get(cmd.device, 0) + 1

    def _flush_to_disk(self) -> None:
        try:
            for dev in self._devices:
                # ECG
                ebuf = self._ecg_bufs.get(dev, [])
                if ebuf:
                    f = self._ecg_files.get(dev)
                    if f:
                        f.writelines(ebuf)
                        f.flush()
                    ebuf.clear()

                # HR
                hbuf = self._hr_bufs.get(dev, [])
                if hbuf:
                    f = self._hr_files.get(dev)
                    if f:
                        f.writelines(hbuf)
                        f.flush()
                    hbuf.clear()
        except Exception as e:
            self._log_fn(f"[TXT] Flush error: {e}")

    def _close_files(self) -> None:
        dur = time.perf_counter() - self._t0
        total_ecg = sum(self._ecg_counts.values())
        total_hr = sum(self._hr_counts.values())

        for dev in self._devices:
            # Write footer stats as comments
            f_hr = self._hr_files.get(dev)
            if f_hr:
                try:
                    f_hr.write(f"# Duration: {dur:.1f}s\n")
                    f_hr.write(f"# Total HR updates: {self._hr_counts.get(dev, 0)}\n")
                    f_hr.close()
                except Exception:
                    pass

            f_ecg = self._ecg_files.get(dev)
            if f_ecg:
                try:
                    f_ecg.write(f"# Duration: {dur:.1f}s\n")
                    f_ecg.write(f"# Total samples: {self._ecg_counts.get(dev, 0)}\n")
                    f_ecg.close()
                except Exception:
                    pass

        self._log_fn(
            f"[TXT] Closed files | {dur:.1f}s | ECG:{total_ecg} | HR:{total_hr}"
        )

    # ------------------------------------------------------------------
    # Static helpers
    # ------------------------------------------------------------------

    @staticmethod
    def generate_filename(output_dir: str | Path) -> Path:
        """Return output directory (TXT files go inside)."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        return Path(output_dir) / f"session_{ts}"
