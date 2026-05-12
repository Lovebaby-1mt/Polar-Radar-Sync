"""Tests for SignalBuffer."""
import pytest
import time
from polar_sync.signal.buffer import SignalBuffer


class TestSignalBuffer:
    def test_push_ecg(self):
        buf = SignalBuffer()
        buf.push_ecg(time.perf_counter(), [1.0, 2.0, 3.0])
        assert buf.ecg_samples_received == 3
        assert buf.ecg_chunks_received == 1

    def test_push_hr(self):
        buf = SignalBuffer()
        buf.push_hr(time.perf_counter(), 72.0, [800.0, 850.0])
        assert buf.hr_updates_received == 1
        assert buf.current_bpm == 72.0

    def test_reset_display(self):
        buf = SignalBuffer()
        buf.push_ecg(time.perf_counter(), [1.0, 2.0])
        buf.reset_display()
        t, v = buf.get_ecg_arrays()
        assert len(t) == 0
        assert len(v) == 0
        assert buf.ecg_samples_received == 0  # stats reset

    def test_reset_all(self):
        buf = SignalBuffer()
        buf.push_ecg(time.perf_counter(), [1.0])
        buf.push_hr(time.perf_counter(), 72.0, [])
        buf.reset_all()
        t, v = buf.get_ecg_arrays()
        assert len(v) == 0
        chunks = buf.drain_rec_ecg()
        assert len(chunks) == 0

    def test_drain_rec(self):
        buf = SignalBuffer()
        buf.push_ecg(1.0, [10.0, 20.0])
        buf.push_ecg(2.0, [30.0])
        chunks = buf.drain_rec_ecg()
        assert len(chunks) == 2
        # After drain, should be empty
        assert len(buf.drain_rec_ecg()) == 0

    def test_effective_rate(self):
        buf = SignalBuffer()
        now = time.perf_counter()
        buf.push_ecg(now - 1.5, list(range(130)))  # 130 samples 1.5s ago
        buf.push_ecg(now, list(range(130)))          # 130 samples now
        rate = buf.effective_rate()
        assert rate >= 100  # ~130/s over 2s window

    def test_correct_baseline(self):
        buf = SignalBuffer()
        # Push 200 samples centered at 500
        now = time.perf_counter()
        for i in range(200):
            buf.push_ecg(now + i * 0.01, [500.0 + (i % 10)])
        baseline = buf.correct_baseline(tail_samples=200)
        assert abs(baseline - 504.5) < 1.0  # mean of 500..509
