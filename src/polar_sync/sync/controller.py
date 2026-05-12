"""
Recording controller — the brain that wires devices, radar, and storage together.

Orchestrates:
  - Per-device connect / disconnect (independent)
  - ARM / DISARM  (enter/leave radar monitoring mode)
  - START / STOP  (begin/end recording)
  - HARD RESET    (disconnect everything, return to SCANNING)
  - SOFT RESET    (clear signals, keep connections)
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PyQt6.QtCore import QObject, Qt, pyqtSignal

if TYPE_CHECKING:
    from polar_sync.devices.polar import DeviceManager
    from polar_sync.devices.radar import RadarMonitor

from polar_sync.signal.reset import hard_reset, soft_reset
from polar_sync.state import DeviceState, RecordingMode, StateMachine
from polar_sync.storage.txt_writer import TXTWriter
from polar_sync.sync.watchdog import ConnectionWatchdog

_logger = logging.getLogger("polar_sync.sync.controller")


class RecordingController(QObject):
    """
    Central recording controller.

    Signals
    -------
    state_changed : (from_state, to_state)
    log : (message,)
    device_connected : (mac,)
    device_disconnected : (mac,)
    device_streaming : (mac,)
    device_failed : (mac, error_msg)
    recording_started : (filename,)
    recording_stopped : ()
    """

    state_changed = pyqtSignal(str, str)
    log = pyqtSignal(str)
    device_connected = pyqtSignal(str)
    device_disconnected = pyqtSignal(str)
    device_streaming = pyqtSignal(str)
    device_failed = pyqtSignal(str, str)
    device_degraded = pyqtSignal(str, str)
    recording_started = pyqtSignal(str)
    recording_stopped = pyqtSignal()

    def __init__(
        self,
        state_machine: StateMachine,
        device_manager: DeviceManager,
        radar_monitor: RadarMonitor,
        pre_trigger_ms: float = 500.0,
        cfg: dict | None = None,
    ):
        super().__init__()
        self._sm = state_machine
        self._dm = device_manager
        self._radar = radar_monitor
        self._cfg = cfg or {}
        self._writer: TXTWriter | None = None
        self._mode = RecordingMode.SYNC
        self._output_dir: Path = Path(".")

        # Connect state machine transitions
        self._sm.on_transition.append(self._on_state_change)

        # Connect radar signals with QueuedConnection (radar emits from UDP thread)
        self._radar.trigger_detected.connect(
            self._on_radar_trigger, Qt.ConnectionType.QueuedConnection
        )
        self._radar.stop_detected.connect(
            self._on_radar_stop, Qt.ConnectionType.QueuedConnection
        )

        self._pre_trigger_ms = pre_trigger_ms  # padding before trigger
        self._ecg_sr: int = self._cfg.get("polar", {}).get("ecg_sample_rate", 130)
        self._ecg_res: int = self._cfg.get("polar", {}).get("ecg_resolution", 14)
        self._drain_running = False
        self._drain_thread: threading.Thread | None = None

        # WARMUP stability tracking
        self._stable_start: dict[str, float] = {}
        self._stable_window = float(self._cfg.get("polar", {}).get("stable_window", 3.0))
        self._stable_rate_min = float(self._cfg.get("polar", {}).get("stable_rate_min", 100.0))

        # Health watchdog
        sync_cfg = self._cfg.get("sync", {})
        self._watchdog = ConnectionWatchdog(
            stale_timeout=sync_cfg.get("stale_timeout", 5.0),
            degraded_rate_min=float(self._cfg.get("polar", {}).get("stable_rate_min", 100)),
        )
        self._watchdog.device_health_changed.connect(self._on_device_health)

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def state(self) -> DeviceState:
        return self._sm.state

    @property
    def mode(self) -> RecordingMode:
        return self._mode

    @mode.setter
    def mode(self, m: RecordingMode) -> None:
        self._mode = m

    @property
    def output_dir(self) -> Path:
        return self._output_dir

    @output_dir.setter
    def output_dir(self, p: str | Path) -> None:
        self._output_dir = Path(p)

    # ------------------------------------------------------------------
    # Per-device connect / disconnect
    # ------------------------------------------------------------------

    def connect_device(self, mac: str, name: str) -> None:
        """Connect a single device. Independent of other devices."""
        # Add to device manager if not already there
        c = self._dm.add_device(mac, name)

        if c.connected:
            self._emit_log(f"[{name}] Already connected")
            return

        self._emit_log(f"[{name}] Connecting {mac}...")
        ok = self._dm.connect_device(mac, self._emit_log)
        if ok:
            self.device_connected.emit(mac)
            self._emit_log(f"[{name}] Connected, starting streams...")
            streaming = self._dm.start_device_streams(mac, self._emit_log)
            if streaming:
                self.device_streaming.emit(mac)
                self._update_global_state()
            else:
                self.device_failed.emit(mac, "Stream start failed")
        else:
            self.device_failed.emit(mac, "Connection failed")

    def disconnect_device(self, mac: str, name: str) -> None:
        """Disconnect a single device."""
        c = self._dm.get_by_mac(mac)
        if not c:
            return

        # If recording, check if this is the last streaming device
        was_streaming = c.streaming
        self._dm.stop_device(mac)
        self.device_disconnected.emit(mac)
        self._emit_log(f"[{name}] Disconnected")

        # If we were recording and this was the last device, stop recording
        if self._sm.state == DeviceState.RECORDING and was_streaming:
            any_streaming = any(c.streaming for c in self._dm.collectors.values())
            if not any_streaming:
                self.stop_recording()

        self._update_global_state()

    def _update_global_state(self) -> None:
        """Update global state based on per-device states."""
        any_connected = any(c.connected for c in self._dm.collectors.values())
        any_streaming = any(c.streaming for c in self._dm.collectors.values())

        if self._sm.state == DeviceState.RECORDING:
            return  # don't change state while recording

        if any_streaming and self._sm.state == DeviceState.SCANNING:
            self._sm.transition(DeviceState.WARMUP)
            # Record stable start for all currently streaming devices
            now = time.perf_counter()
            for mac, c in self._dm.collectors.items():
                if c.streaming:
                    self._stable_start.setdefault(mac, now)
        elif not any_connected and self._sm.state != DeviceState.SCANNING:
            self._sm.transition(DeviceState.SCANNING)

    def get_device_rate(self, mac: str) -> float:
        c = self._dm.get_by_mac(mac)
        return c.buffer.effective_rate() if c else 0.0

    def check_warmup_stability(self) -> None:
        """Called from UI tick. Promotes WARMUP→READY when rate is stable."""
        if self._sm.state != DeviceState.WARMUP:
            return
        now = time.perf_counter()
        for mac, c in self._dm.collectors.items():
            if not c.streaming:
                continue
            rate = c.buffer.effective_rate()
            start = self._stable_start.get(mac, now)
            if rate >= self._stable_rate_min and (now - start) >= self._stable_window:
                self._sm.transition(DeviceState.READY)
                self._emit_log(f"[{c.name}] Stable at {rate:.0f} Hz → READY")
                return
            if rate < self._stable_rate_min:
                self._stable_start[mac] = now

    # ------------------------------------------------------------------
    # Recording control
    # ------------------------------------------------------------------

    def arm(self) -> bool:
        if self._mode != RecordingMode.SYNC:
            return False
        if not self._sm.can_transition(DeviceState.ARMED):
            return False

        self._radar.arm()
        self._sm.transition(DeviceState.ARMED)
        self._emit_log("ARMED - waiting for radar trigger...")
        return True

    def disarm(self) -> bool:
        if not self._sm.can_transition(DeviceState.READY):
            return False
        self._radar.disarm()
        self._sm.transition(DeviceState.READY)
        self._emit_log("DISARMED")
        return True

    def start_recording(self, output_dir: str | Path | None = None, trigger_time: str | None = None) -> bool:
        if self._sm.state not in (DeviceState.ARMED, DeviceState.READY):
            return False

        odir = Path(output_dir) if output_dir else self._output_dir
        odir.mkdir(parents=True, exist_ok=True)

        # Collect streaming devices
        streaming_devices = [
            c.name for c in self._dm.collectors.values() if c.streaming
        ]
        if not streaming_devices:
            self._emit_log("No streaming devices to record")
            return False

        # --- Pre-trigger padding ---
        # Grab last N ms from display buffer BEFORE starting writer
        pre_padding: dict[str, tuple] = {}  # name -> (t_arr, v_arr)
        pre_hr: dict[str, tuple] = {}        # name -> (t_arr, v_arr)
        if trigger_time and self._pre_trigger_ms > 0:
            for _mac, c in self._dm.collectors.items():
                if not c.streaming:
                    continue
                t_ecg, v_ecg = c.buffer.get_last_ms(self._pre_trigger_ms)
                t_hr, v_hr = c.buffer.get_hr_arrays()
                if len(t_ecg) > 0:
                    pre_padding[c.name] = (t_ecg, v_ecg)
                    self._emit_log(
                        f"[{c.name}] Pre-trigger padding: {len(v_ecg)} samples "
                        f"({self._pre_trigger_ms:.0f} ms)"
                    )
                if len(t_hr) > 0:
                    pre_hr[c.name] = (t_hr, v_hr)

        # --- Start writer ---
        session_dir = TXTWriter.generate_filename(odir)
        self._writer = TXTWriter(
            path_prefix=session_dir,
            devices=streaming_devices,
            sample_rate=self._ecg_sr,
            ecg_resolution=self._ecg_res,
            flush_interval=2.0,
        )
        self._writer.start(self._emit_log)
        self._writer.queue_event(
            f"START @ {datetime.now().isoformat()} (mode={self._mode.value})"
        )
        if trigger_time:
            self._writer.queue_event(f"TRIGGER_TIME: {trigger_time}")
            self._writer.queue_event(f"PRE_TRIGGER_PADDING_MS: {self._pre_trigger_ms}")

        # --- Write pre-trigger padding (batched) ---
        for name, (t_arr, v_arr) in pre_padding.items():
            if len(v_arr) > 0:
                self._writer.queue_ecg(name, float(t_arr[0]), [float(v) for v in v_arr])
        for name, (t_arr, v_arr) in pre_hr.items():
            for i in range(len(v_arr)):
                self._writer.queue_hr(name, float(t_arr[i]), float(v_arr[i]), [])

        self._sm.transition(DeviceState.RECORDING)
        self._start_drain()
        self.recording_started.emit(str(session_dir))
        self._emit_log(f"Recording -> {session_dir.name}")
        return True

    def stop_recording(self) -> bool:
        if self._sm.state != DeviceState.RECORDING:
            return False

        self._stop_drain()
        if self._writer:
            self._writer.queue_event(f"STOP @ {datetime.now().isoformat()}")
            self._writer.stop()
            self._writer = None

        self._radar.disarm()
        self._sm.transition(DeviceState.READY)
        self.recording_stopped.emit()
        self._emit_log("Recording stopped, file saved")
        return True

    # ------------------------------------------------------------------
    # Resets
    # ------------------------------------------------------------------

    def hard_reset(self) -> None:
        was_recording = self._sm.state == DeviceState.RECORDING
        if was_recording:
            self._stop_drain()
            if self._writer:
                try:
                    self._writer.stop()
                except Exception as e:
                    _logger.debug("Writer stop error during hard reset: %s", e)
                self._writer = None

        self._dm.stop_all()
        self._radar.disarm()
        self._radar.reset_detection()

        # Create fresh buffers for state machine
        hard_reset({}, self._sm)
        self._emit_log("HARD RESET - all devices disconnected")

    def soft_reset(self) -> bool:
        if not self._sm.can_soft_reset():
            self._emit_log("Soft reset not allowed while recording")
            return False

        baselines = soft_reset(self._dm.all_buffers)
        for name, bl in baselines.items():
            self._emit_log(f"[{name}] Baseline corrected: {bl:.2f}")
        self._radar.reset_detection()
        self._emit_log("SIGNAL RESET - buffers cleared")
        return True

    # ------------------------------------------------------------------
    # Radar signal handlers
    # ------------------------------------------------------------------

    def _on_radar_trigger(self) -> None:
        trigger_time = datetime.now().isoformat()
        self._emit_log(f"*** RADAR TRIGGER @ {trigger_time} ***")
        if self._mode == RecordingMode.SYNC and self._sm.state == DeviceState.ARMED:
            self.start_recording(trigger_time=trigger_time)

    def _on_radar_stop(self) -> None:
        self._emit_log("*** RADAR STOP DETECTED ***")
        if self._sm.state == DeviceState.RECORDING:
            self.stop_recording()

    # ------------------------------------------------------------------
    # Drain thread
    # ------------------------------------------------------------------

    def _start_drain(self) -> None:
        self._drain_running = True
        self._drain_thread = threading.Thread(
            target=self._drain_loop, name="buffer-drain", daemon=True
        )
        self._drain_thread.start()

    def _stop_drain(self) -> None:
        self._drain_running = False
        if self._drain_thread:
            self._drain_thread.join(timeout=5)
            self._drain_thread = None

    def _drain_loop(self) -> None:
        while self._drain_running:
            if not self._writer:
                break
            for mac, c in self._dm.collectors.items():
                if not c.streaming:
                    continue
                name = c.name
                chunks = c.buffer.drain_rec_ecg()
                for ts, samples in chunks:
                    self._writer.queue_ecg(name, ts, samples)
                hr_chunks = c.buffer.drain_rec_hr()
                for ts, bpm, rris in hr_chunks:
                    self._writer.queue_hr(name, ts, bpm, rris)

                # Health check
                rate = c.buffer.effective_rate()
                self._watchdog.check(mac, name, c.streaming, rate)

            time.sleep(0.5)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _on_state_change(self, event) -> None:
        self.state_changed.emit(str(event.from_state), str(event.to_state))

    def _on_device_health(self, health) -> None:
        """Handle device health changes from watchdog."""
        self.device_degraded.emit(health.mac, health.message)
        self._emit_log(f"[{health.name}] Health: {health.level} — {health.message}")

    def _emit_log(self, msg: str) -> None:
        self.log.emit(msg)
