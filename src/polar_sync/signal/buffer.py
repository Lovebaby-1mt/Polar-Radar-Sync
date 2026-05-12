"""
Ring buffers for ECG/HR signal storage.

Two tiers:
  - **Display buffer**: fixed-length deque for UI plotting.
  - **Recording buffer**: dynamically-growing list for HDF5 capture.

Thread-safety: all mutations go through ``_lock``.
"""

from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np


class SignalBuffer:
    """
    Per-device signal buffer pair (display + recording).

    Parameters
    ----------
    display_maxlen : int
        Max samples kept for real-time plotting (default 1300 = 10s @ 130Hz).
    """

    def __init__(self, display_maxlen: int = 1300, sample_rate: int = 130):
        self._lock = threading.Lock()
        self._sample_rate = sample_rate

        # Display ring buffers — store individual samples with per-sample timestamps
        self.display_t: deque[float] = deque(maxlen=display_maxlen)
        self.display_v: deque[float] = deque(maxlen=display_maxlen)

        # Recording buffer (grows unbounded until drain)
        self.rec_chunks: list[tuple[float, list[float]]] = []
        self.rec_total_samples: int = 0

        # HR ring
        self.hr_display_t: deque[float] = deque(maxlen=300)
        self.hr_display_v: deque[float] = deque(maxlen=300)
        self.hr_chunks: list[tuple[float, float, list[float]]] = []

        # Statistics
        self.ecg_chunks_received: int = 0
        self.ecg_samples_received: int = 0
        self.hr_updates_received: int = 0
        self.current_bpm: float = 0.0

        # Rate tracking: (wall_clock, chunk_size) for last few seconds
        self._rate_window: deque[tuple[float, int]] = deque(maxlen=500)

        # Cached effective rate (avoids redundant computation)
        self._rate_cache: float = 0.0
        self._rate_cache_ts: float = 0.0
        self._RATE_CACHE_TTL: float = 0.5  # seconds

        # Last chunk timestamp for generating per-sample timestamps
        self._last_chunk_ts: float = 0.0

    # ------------------------------------------------------------------
    # Push data (called from BLE callback threads)
    # ------------------------------------------------------------------

    def push_ecg(self, perf_ts: float, samples: list[float]) -> None:
        """
        Append ECG chunk from BLE callback.

        Generates per-sample timestamps based on sample rate, so display_t
        and display_v always have matching lengths.
        """
        with self._lock:
            n = len(samples)
            self.ecg_chunks_received += 1
            self.ecg_samples_received += n
            self._rate_window.append((time.perf_counter(), n))

            # Generate per-sample timestamps: newest sample = perf_ts,
            # earlier samples = perf_ts - (n-1-i)/sample_rate
            dt = 1.0 / self._sample_rate
            ts_list = [perf_ts - (n - 1 - i) * dt for i in range(n)]
            self.display_t.extend(ts_list)
            self.display_v.extend(samples)

            # Recording: keep everything
            if self.rec_chunks is not None:
                self.rec_chunks.append((perf_ts, samples))
                self.rec_total_samples += n

    def push_hr(self, perf_ts: float, bpm: float, rris: list[float]) -> None:
        """Append HR update from BLE callback."""
        with self._lock:
            self.hr_updates_received += 1
            self.current_bpm = bpm
            self.hr_display_t.append(perf_ts)
            self.hr_display_v.append(bpm)
            if self.hr_chunks is not None:
                self.hr_chunks.append((perf_ts, bpm, rris))

    # ------------------------------------------------------------------
    # Read for display
    # ------------------------------------------------------------------

    def get_ecg_arrays(self) -> tuple[np.ndarray, np.ndarray]:
        """Return (timestamps, values) numpy arrays for plotting."""
        with self._lock:
            if not self.display_v:
                return np.array([]), np.array([])
            t_snap = list(self.display_t)
            v_snap = list(self.display_v)
        return np.array(t_snap), np.array(v_snap)

    def get_hr_arrays(self) -> tuple[np.ndarray, np.ndarray]:
        with self._lock:
            if not self.hr_display_v:
                return np.array([]), np.array([])
            t_snap = list(self.hr_display_t)
            v_snap = list(self.hr_display_v)
        return np.array(t_snap), np.array(v_snap)

    # ------------------------------------------------------------------
    # Drain recording buffers (called by HDF5Writer)
    # ------------------------------------------------------------------

    def drain_rec_ecg(self) -> list[tuple[float, list[float]]]:
        """Drain all pending ECG recording chunks and clear."""
        with self._lock:
            chunks = self.rec_chunks
            self.rec_chunks = []
            return chunks

    def drain_rec_hr(self) -> list[tuple[float, float, list[float]]]:
        with self._lock:
            chunks = self.hr_chunks
            self.hr_chunks = []
            return chunks

    # ------------------------------------------------------------------
    # Reset
    # ------------------------------------------------------------------

    def reset_display(self) -> None:
        """Soft reset: clear display buffers + statistics, keep recording."""
        with self._lock:
            self.display_t.clear()
            self.display_v.clear()
            self.hr_display_t.clear()
            self.hr_display_v.clear()
            self._rate_window.clear()
            self.ecg_chunks_received = 0
            self.ecg_samples_received = 0
            self.hr_updates_received = 0
            self.current_bpm = 0.0

    def reset_all(self) -> None:
        """Hard reset: clear everything including recording buffers."""
        with self._lock:
            self.display_t.clear()
            self.display_v.clear()
            self.hr_display_t.clear()
            self.hr_display_v.clear()
            self.rec_chunks = []
            self.rec_total_samples = 0
            self.hr_chunks = []
            self._rate_window.clear()
            self.ecg_chunks_received = 0
            self.ecg_samples_received = 0
            self.hr_updates_received = 0
            self.current_bpm = 0.0

    def correct_baseline(self, tail_samples: int = 200) -> float:
        """
        Compute baseline offset from the tail of display buffer and subtract it.

        Returns the computed baseline value.
        """
        with self._lock:
            if len(self.display_v) < tail_samples:
                return 0.0
            baseline = float(np.mean(list(self.display_v)[-tail_samples:]))
            self.display_v = deque(
                (v - baseline for v in self.display_v),
                maxlen=self.display_v.maxlen,
            )
        return baseline

    # ------------------------------------------------------------------
    # Combined snapshot (single lock acquisition for UI tick)
    # ------------------------------------------------------------------

    def snapshot(self) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, float]:
        """
        Return (ecg_t, ecg_v, hr_t, hr_v, rate) in a single lock acquisition.

        Replaces separate calls to get_ecg_arrays + get_hr_arrays + effective_rate.
        """
        with self._lock:
            if self.display_v:
                t_ecg = np.array(list(self.display_t))
                v_ecg = np.array(list(self.display_v))
            else:
                t_ecg = np.array([])
                v_ecg = np.array([])
            if self.hr_display_v:
                t_hr = np.array(list(self.hr_display_t))
                v_hr = np.array(list(self.hr_display_v))
            else:
                t_hr = np.array([])
                v_hr = np.array([])
            rate = self._compute_rate_locked()
        return t_ecg, v_ecg, t_hr, v_hr, rate

    # ------------------------------------------------------------------
    # Effective sample rate
    # ------------------------------------------------------------------

    def _compute_rate_locked(self) -> float:
        """Compute rate. Caller must hold self._lock."""
        now = time.perf_counter()
        window = 2.0
        total = 0
        for ts, n in reversed(self._rate_window):
            if now - ts > window:
                break
            total += n
        return total / window

    def get_last_ms(self, ms: float) -> tuple[np.ndarray, np.ndarray]:
        """
        Get ECG samples from the last ``ms`` milliseconds.

        Returns (timestamps, values) as numpy arrays.
        Used for pre-trigger padding.
        """
        with self._lock:
            if not self.display_v:
                return np.array([]), np.array([])
            now = time.perf_counter()
            t_snap = list(self.display_t)
            v_snap = list(self.display_v)
        t = np.array(t_snap)
        v = np.array(v_snap)
        mask = t >= (now - ms / 1000.0)
        return t[mask], v[mask]

    def effective_rate(self) -> float:
        """
        Compute effective ECG sample rate over the last 2 seconds.

        Returns cached value if called within TTL, avoiding redundant computation.
        """
        now = time.perf_counter()
        if now - self._rate_cache_ts < self._RATE_CACHE_TTL:
            return self._rate_cache
        with self._lock:
            self._rate_cache = self._compute_rate_locked()
            self._rate_cache_ts = now
            return self._rate_cache
