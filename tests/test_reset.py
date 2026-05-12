"""Tests for reset operations."""
import pytest
from polar_sync.signal.reset import soft_reset, hard_reset
from polar_sync.signal.buffer import SignalBuffer
from polar_sync.state import StateMachine, DeviceState


class TestSoftReset:
    def test_clears_display_not_recording(self):
        buf = SignalBuffer()
        buf.push_ecg(1.0, [1.0, 2.0])
        buf.push_hr(1.0, 72.0, [])

        baselines = soft_reset({"dev1": buf})
        assert "dev1" in baselines
        # Display should be empty
        _, v = buf.get_ecg_arrays()
        assert len(v) == 0
        # Recording buffer should be empty too (was in display, not rec)
        assert buf.ecg_samples_received == 0


class TestHardReset:
    def test_clears_everything_and_resets_state(self):
        buf = SignalBuffer()
        buf.push_ecg(1.0, [1.0, 2.0])
        sm = StateMachine()
        sm.transition(DeviceState.WARMUP)
        sm.transition(DeviceState.READY)

        hard_reset({"dev1": buf}, sm)
        assert sm.state == DeviceState.SCANNING
        _, v = buf.get_ecg_arrays()
        assert len(v) == 0
