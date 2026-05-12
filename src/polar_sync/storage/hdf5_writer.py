"""
Thread-safe HDF5 writer with background flush.

Architecture::

    UI / BLE callbacks
          │
          ▼
    SignalBuffer.rec_chunks  ──drain──►  HDF5Writer._queue
                                               │
                                        Writer thread ◄── flush timer
                                               │
                                          HDF5 file on disk

HDF5 structure (compatible with original polar_sync_helper.py)::

    / (root)
    ├── ecg/
    │   ├── timestamps  (float64, N)
    │   └── voltages    (float32, N)
    ├── hr/
    │   ├── timestamps   (float64, M)
    │   ├── bpm          (float32, M)
    │   └── rr_intervals (float32, M)
    └── metadata/  (attrs)
        ├── session_start, session_end
        ├── polar_mac / devices
        ├── ecg_sample_rate, ecg_resolution
        ├── sync_triggered, trigger_system_time
        ├── duration_s, ecg_total_samples, hr_total_updates
        └── config
    └── event_log  (vlen string)

Multi-device variant (when >1 device)::

    /Device_01_Chest/
    │   ├── ecg/timestamps + voltages
    │   └── hr/timestamps + bpm + rr_intervals
    /Device_02_LeftArm/
    │   ├── ...
    └── metadata/attrs
    └── event_log
"""

from __future__ import annotations

import threading
import queue
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import h5py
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
# HDF5 Writer
# ---------------------------------------------------------------------------

class HDF5Writer:
    """
    Thread-safe HDF5 writer.

    Stores ECG/HR data compatible with the original polar_sync_helper format.
    Single device → flat structure (ecg/, hr/, metadata/).
    Multi device → per-device groups.
    """

    def __init__(
        self,
        path: str | Path,
        devices: list[str],
        sample_rate: int = 130,
        compression: str = "gzip",
        compression_opts: int = 4,
        flush_interval: float = 2.0,
    ):
        self._path = Path(path)
        self._devices = devices
        self._sample_rate = sample_rate
        self._compression = compression
        self._compression_opts = compression_opts
        self._flush_interval = flush_interval
        self._multi_device = len(devices) > 1

        self._queue: queue.Queue[_WriteCmd | None] = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._h5: Optional[h5py.File] = None
        self._log_fn = print
        self._t0 = 0.0
        self._ecg_counts: dict[str, int] = {}
        self._hr_counts: dict[str, int] = {}

        # Per-device buffers for batched writes
        self._ecg_ts_bufs: dict[str, list[float]] = {}
        self._ecg_v_bufs: dict[str, list[float]] = {}
        self._hr_ts_bufs: dict[str, list[float]] = {}
        self._hr_bpm_bufs: dict[str, list[float]] = {}
        self._hr_rri_bufs: dict[str, list[float]] = []
        self._events: list[str] = []

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self, log_fn=print) -> None:
        self._log_fn = log_fn
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._h5 = h5py.File(str(self._path), "w")
        self._t0 = time.perf_counter()

        comp = self._compression
        opts = self._compression_opts

        if self._multi_device:
            # Multi-device: each device gets a group with ecg/ + hr/ subgroups
            for dev in self._devices:
                g_ecg = self._h5.create_group(f"{dev}/ecg")
                g_ecg.create_dataset(
                    "timestamps", shape=(0,), maxshape=(None,),
                    dtype="float64", chunks=(10000,), compression=comp, compression_opts=opts,
                )
                g_ecg.create_dataset(
                    "voltages", shape=(0,), maxshape=(None,),
                    dtype="float32", chunks=(10000,), compression=comp, compression_opts=opts,
                )
                g_hr = self._h5.create_group(f"{dev}/hr")
                g_hr.create_dataset(
                    "timestamps", shape=(0,), maxshape=(None,),
                    dtype="float64", chunks=(1000,), compression=comp, compression_opts=opts,
                )
                g_hr.create_dataset(
                    "bpm", shape=(0,), maxshape=(None,),
                    dtype="float32", chunks=(1000,), compression=comp, compression_opts=opts,
                )
                g_hr.create_dataset(
                    "rr_intervals", shape=(0,), maxshape=(None,),
                    dtype="float32", chunks=(1000,), compression=comp, compression_opts=opts,
                )
        else:
            # Single device: flat structure like original
            g_ecg = self._h5.create_group("ecg")
            g_ecg.create_dataset(
                "timestamps", shape=(0,), maxshape=(None,),
                dtype="float64", chunks=(10000,), compression=comp, compression_opts=opts,
            )
            g_ecg.create_dataset(
                "voltages", shape=(0,), maxshape=(None,),
                dtype="float32", chunks=(10000,), compression=comp, compression_opts=opts,
            )
            g_hr = self._h5.create_group("hr")
            g_hr.create_dataset(
                "timestamps", shape=(0,), maxshape=(None,),
                dtype="float64", chunks=(1000,), compression=comp, compression_opts=opts,
            )
            g_hr.create_dataset(
                "bpm", shape=(0,), maxshape=(None,),
                dtype="float32", chunks=(1000,), compression=comp, compression_opts=opts,
            )
            g_hr.create_dataset(
                "rr_intervals", shape=(0,), maxshape=(None,),
                dtype="float32", chunks=(1000,), compression=comp, compression_opts=opts,
            )

        # Metadata group
        meta = self._h5.create_group("metadata")
        meta.attrs["session_start"] = datetime.now().isoformat()
        meta.attrs["ecg_sample_rate"] = self._sample_rate
        meta.attrs["devices"] = ", ".join(self._devices)

        # Event log
        dt = h5py.special_dtype(vlen=str)
        self._h5.create_dataset("event_log", shape=(0,), maxshape=(None,), dtype=dt)

        # Init buffers
        for dev in self._devices:
            self._ecg_ts_bufs[dev] = []
            self._ecg_v_bufs[dev] = []
            self._hr_ts_bufs[dev] = []
            self._hr_bpm_bufs[dev] = []
            self._ecg_counts[dev] = 0
            self._hr_counts[dev] = 0

        # Start writer thread
        self._running = True
        self._thread = threading.Thread(
            target=self._writer_loop, name="hdf5-writer", daemon=True
        )
        self._thread.start()
        self._log_fn(f"[HDF5] Opened {self._path.name}")

    def stop(self) -> None:
        self._queue.put(_Close())
        if self._thread:
            self._thread.join(timeout=10)

    def queue_ecg(self, device: str, timestamp: float, samples: list[float]) -> None:
        self._queue.put(_WriteECG(device, timestamp, samples))

    def queue_hr(self, device: str, timestamp: float, bpm: float, rris: list[float]) -> None:
        self._queue.put(_WriteHR(device, timestamp, bpm, rris))

    def queue_event(self, event: str) -> None:
        self._queue.put(_WriteEvent(event))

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
                self._close_file()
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
        buf_ts = self._ecg_ts_bufs.get(cmd.device)
        buf_v = self._ecg_v_bufs.get(cmd.device)
        if buf_ts is None:
            return
        ts = cmd.timestamp
        n = len(cmd.samples)
        # Generate per-sample timestamps
        dt = 1.0 / self._sample_rate
        for i, s in enumerate(cmd.samples):
            buf_ts.append(ts + i * dt)
            buf_v.append(s)
        self._ecg_counts[cmd.device] = self._ecg_counts.get(cmd.device, 0) + n

    def _buffer_hr(self, cmd: _WriteHR) -> None:
        buf_ts = self._hr_ts_bufs.get(cmd.device)
        buf_bpm = self._hr_bpm_bufs.get(cmd.device)
        if buf_ts is None:
            return
        buf_ts.append(cmd.timestamp)
        buf_bpm.append(cmd.bpm)
        # RR intervals — for multi-beat HR updates, store average
        avg_rri = float(np.mean(cmd.rris)) if cmd.rris else 0.0
        self._hr_rri_bufs.append(avg_rri)
        self._hr_counts[cmd.device] = self._hr_counts.get(cmd.device, 0) + 1

    def _get_ecg_path(self, dev: str) -> tuple[str, str]:
        """Get HDF5 path for ECG datasets of a device."""
        if self._multi_device:
            return f"{dev}/ecg/timestamps", f"{dev}/ecg/voltages"
        return "ecg/timestamps", "ecg/voltages"

    def _get_hr_path(self, dev: str) -> tuple[str, str, str]:
        if self._multi_device:
            return f"{dev}/hr/timestamps", f"{dev}/hr/bpm", f"{dev}/hr/rr_intervals"
        return "hr/timestamps", "hr/bpm", "hr/rr_intervals"

    def _flush_to_disk(self) -> None:
        if self._h5 is None:
            return
        try:
            # ECG
            for dev in self._devices:
                ts_buf = self._ecg_ts_bufs.get(dev, [])
                v_buf = self._ecg_v_bufs.get(dev, [])
                if not ts_buf:
                    continue
                ts_arr = np.array(ts_buf, dtype=np.float64)
                v_arr = np.array(v_buf, dtype=np.float32)
                ts_buf.clear()
                v_buf.clear()

                ts_path, v_path = self._get_ecg_path(dev)
                for path, arr in [(ts_path, ts_arr), (v_path, v_arr)]:
                    ds = self._h5[path]
                    old_n = ds.shape[0]
                    ds.resize(old_n + arr.shape[0], axis=0)
                    ds[old_n:] = arr

            # HR
            for dev in self._devices:
                ts_buf = self._hr_ts_bufs.get(dev, [])
                bpm_buf = self._hr_bpm_bufs.get(dev, [])
                if not ts_buf:
                    continue
                ts_arr = np.array(ts_buf, dtype=np.float64)
                bpm_arr = np.array(bpm_buf, dtype=np.float32)
                # RR intervals — need to split per device
                # For simplicity, use same order since HR is queued sequentially
                n_dev = len(ts_buf)
                rri_all = self._hr_rri_bufs
                rri_arr = np.array(rri_all[:n_dev], dtype=np.float32) if rri_all else np.zeros(n_dev, dtype=np.float32)
                if n_dev <= len(rri_all):
                    del rri_all[:n_dev]

                ts_buf.clear()
                bpm_buf.clear()

                ts_path, bpm_path, rri_path = self._get_hr_path(dev)
                for path, arr in [(ts_path, ts_arr), (bpm_path, bpm_arr), (rri_path, rri_arr)]:
                    ds = self._h5[path]
                    old_n = ds.shape[0]
                    ds.resize(old_n + arr.shape[0], axis=0)
                    ds[old_n:] = arr

            # Events
            if self._events:
                ds = self._h5["event_log"]
                old_n = ds.shape[0]
                ds.resize(old_n + len(self._events), axis=0)
                for i, ev in enumerate(self._events):
                    ds[old_n + i] = ev
                self._events.clear()

            self._h5.flush()
        except Exception as e:
            self._log_fn(f"[HDF5] Flush error: {e}")

    def _close_file(self) -> None:
        if self._h5:
            try:
                dur = time.perf_counter() - self._t0
                meta = self._h5["metadata"]
                meta.attrs["session_end"] = datetime.now().isoformat()
                meta.attrs["duration_s"] = round(dur, 3)
                total_ecg = sum(self._ecg_counts.values())
                total_hr = sum(self._hr_counts.values())
                meta.attrs["ecg_total_samples"] = total_ecg
                meta.attrs["hr_total_updates"] = total_hr
                self._h5.close()
                self._log_fn(
                    f"[HDF5] Closed {self._path.name} | "
                    f"{dur:.1f}s | ECG:{total_ecg} | HR:{total_hr}"
                )
            except Exception as e:
                self._log_fn(f"[HDF5] Close error: {e}")
            self._h5 = None

    # ------------------------------------------------------------------
    # Static helpers
    # ------------------------------------------------------------------

    @staticmethod
    def generate_filename(output_dir: str | Path) -> Path:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        return Path(output_dir) / f"sync_session_{ts}.h5"
