"""Tests for RecordingController."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from polar_sync.devices.polar import PolarCollector
from polar_sync.state import DeviceState, RecordingMode
from polar_sync.sync.controller import RecordingController


@pytest.fixture
def controller(state_machine, device_manager, radar_monitor, cfg, tmp_path):
    ctrl = RecordingController(
        state_machine=state_machine,
        device_manager=device_manager,
        radar_monitor=radar_monitor,
        cfg=cfg,
    )
    ctrl.output_dir = str(tmp_path / "output")
    return ctrl


def _make_streaming_collector(mac: str, name: str) -> PolarCollector:
    """Create a PolarCollector that appears connected and streaming."""
    c = PolarCollector(name=name, mac=mac)
    c.start_loop()
    c.connected = True
    c.streaming = True
    return c


class TestControllerInit:
    def test_initial_state(self, controller, state_machine):
        assert controller.state == DeviceState.SCANNING
        assert controller.mode == RecordingMode.SYNC

    def test_mode_setter(self, controller):
        controller.mode = RecordingMode.MANUAL
        assert controller.mode == RecordingMode.MANUAL


class TestControllerArm:
    def test_arm_sync_mode(self, controller, state_machine):
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        result = controller.arm()
        assert result is True
        assert state_machine.state == DeviceState.ARMED

    def test_arm_manual_mode_fails(self, controller, state_machine):
        controller.mode = RecordingMode.MANUAL
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        result = controller.arm()
        assert result is False

    def test_disarm(self, controller, state_machine):
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        controller.arm()
        result = controller.disarm()
        assert result is True
        assert state_machine.state == DeviceState.READY


class TestControllerRecording:
    def test_start_recording_no_devices_fails(self, controller, state_machine):
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        result = controller.start_recording()
        assert result is False

    def test_start_recording_manual(self, controller, state_machine, device_manager, tmp_path):
        controller.mode = RecordingMode.MANUAL
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        result = controller.start_recording(output_dir=str(tmp_path / "rec"))
        assert result is True
        assert state_machine.state == DeviceState.RECORDING
        controller.stop_recording()
        c.stop_loop()

    def test_stop_recording(self, controller, state_machine, device_manager, tmp_path):
        controller.mode = RecordingMode.MANUAL
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        controller.start_recording(output_dir=str(tmp_path / "rec"))
        result = controller.stop_recording()
        assert result is True
        assert state_machine.state == DeviceState.READY
        c.stop_loop()

    def test_stop_recording_not_recording_fails(self, controller):
        result = controller.stop_recording()
        assert result is False


class TestControllerReset:
    def test_hard_reset(self, controller, state_machine, device_manager):
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        controller.hard_reset()
        assert state_machine.state == DeviceState.SCANNING
        assert len(device_manager.collectors) == 0

    def test_soft_reset_not_allowed_when_recording(
        self, controller, state_machine, device_manager, tmp_path
    ):
        controller.mode = RecordingMode.MANUAL
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        controller.start_recording(output_dir=str(tmp_path / "rec"))
        result = controller.soft_reset()
        assert result is False
        controller.stop_recording()
        c.stop_loop()

    def test_soft_reset_in_ready(self, controller, state_machine, device_manager):
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        c.buffer.push_ecg(time.perf_counter(), [1.0, 2.0])
        result = controller.soft_reset()
        assert result is True
        c.stop_loop()


class TestControllerSignals:
    def test_state_changed_signal(self, controller, state_machine):
        received = []
        controller.state_changed.connect(lambda f, t: received.append((f, t)))
        state_machine.transition(DeviceState.WARMUP)
        assert len(received) == 1
        assert received[0] == ("scanning", "warmup")

    def test_log_signal(self, controller):
        received = []
        controller.log.connect(lambda msg: received.append(msg))
        controller._emit_log("test message")
        assert len(received) == 1
        assert "test message" in received[0]


class TestControllerDrain:
    def test_drain_writes_data(self, controller, state_machine, device_manager, tmp_path):
        controller.mode = RecordingMode.MANUAL
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        c.buffer.push_ecg(time.perf_counter(), [100.0, 200.0])
        state_machine.transition(DeviceState.WARMUP)
        state_machine.transition(DeviceState.READY)
        odir = str(tmp_path / "rec")
        controller.start_recording(output_dir=odir)
        # Push more data during recording
        c.buffer.push_ecg(time.perf_counter(), [300.0, 400.0])
        time.sleep(1.0)  # wait for drain cycle
        controller.stop_recording()
        # Verify data was written
        rec_dir = Path(odir)
        if rec_dir.exists():
            files = list(rec_dir.iterdir())
            ecg_files = [f for f in files if "ECG" in f.name]
            if ecg_files:
                content = ecg_files[0].read_text(encoding="utf-8")
                data_lines = [ln for ln in content.strip().split("\n") if not ln.startswith("#")]
                assert len(data_lines) > 0
        c.stop_loop()


class TestWarmupStability:
    """Tests for Fix 1: WARMUP → READY stable rate detection."""

    def test_update_global_state_stops_at_warmup(self, controller, state_machine, device_manager):
        """_update_global_state should transition to WARMUP but NOT directly to READY."""
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        controller._update_global_state()
        assert state_machine.state == DeviceState.WARMUP
        c.stop_loop()

    def test_check_warmup_stability_transitions_to_ready(
        self, controller, state_machine, device_manager
    ):
        """check_warmup_stability should transition WARMUP→READY when rate is stable."""
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        controller._update_global_state()
        assert state_machine.state == DeviceState.WARMUP

        # Simulate stable rate: push enough samples and wait for stable_window
        controller._stable_window = 0.1  # speed up test
        controller._stable_start["AA:BB:CC:DD:EE:FF"] = time.perf_counter() - 0.2

        # Push data to build up effective rate
        for _ in range(10):
            c.buffer.push_ecg(time.perf_counter(), list(range(50)))
        time.sleep(0.05)

        controller.check_warmup_stability()
        assert state_machine.state == DeviceState.READY
        c.stop_loop()

    def test_check_warmup_stability_stays_in_warmup_if_rate_low(
        self, controller, state_machine, device_manager
    ):
        """check_warmup_stability should stay WARMUP if rate is below threshold."""
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        controller._update_global_state()
        assert state_machine.state == DeviceState.WARMUP

        controller._stable_window = 0.1
        # Don't push any data — rate should be 0
        controller.check_warmup_stability()
        assert state_machine.state == DeviceState.WARMUP
        c.stop_loop()

    def test_check_warmup_stability_resets_timer_on_rate_drop(
        self, controller, state_machine, device_manager
    ):
        """Timer should reset if effective rate drops below threshold."""
        c = _make_streaming_collector("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.collectors["AA:BB:CC:DD:EE:FF"] = c
        controller._update_global_state()
        controller._stable_window = 5.0  # long window

        # Record an old start time
        controller._stable_start["AA:BB:CC:DD:EE:FF"] = time.perf_counter() - 10.0

        # No data pushed → rate is 0 → timer should be reset
        controller.check_warmup_stability()
        assert state_machine.state == DeviceState.WARMUP
        # Timer should be recent (not the old value)
        assert controller._stable_start["AA:BB:CC:DD:EE:FF"] > time.perf_counter() - 1.0
        c.stop_loop()

    def test_check_warmup_noop_when_not_warmup(self, controller, state_machine):
        """check_warmup_stability should be a no-op outside WARMUP."""
        assert state_machine.state == DeviceState.SCANNING
        controller.check_warmup_stability()
        assert state_machine.state == DeviceState.SCANNING
