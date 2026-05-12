"""
Main application window — v2 with device panel + scanner.

Layout::

    ┌──────────────────────────────────────────────────────────┐
    │  Control Bar (mode, ARM/REC/STOP, reset, path, state)    │
    ├──────────────────────┬───────────────────────────────────┤
    │  Device Panel        │  ECG/HR Plots                     │
    │  [Scan for Devices]  │  ┌──────────────────────────┐    │
    │  ── Device 1 ──      │  │ Device_01 ECG            │    │
    │  ── Device 2 ──      │  ├──────────────────────────┤    │
    │                      │  │ Device_01 HR             │    │
    │                      │  └──────────────────────────┘    │
    ├──────────────────────┴───────────────────────────────────┤
    │  Radar Panel                                            │
    ├──────────────────────────────────────────────────────────┤
    │  Log Console                                            │
    └──────────────────────────────────────────────────────────┘

Keyboard shortcuts:
    SPACE  — Action (ARM / REC / STOP)
    A      — Switch to Mode A (Manual)
    B      — Switch to Mode B (Sync)
    R      — Soft reset (signal)
    X      — Hard reset (device)
    Q/ESC  — Quit
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont, QKeyEvent
from PyQt6.QtWidgets import (
    QLabel,
    QMainWindow,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from polar_sync.devices.polar import DeviceManager
    from polar_sync.devices.radar import RadarMonitor
    from polar_sync.sync.controller import RecordingController

from polar_sync.config import save_user_config
from polar_sync.devices.scanner import DeviceScanner
from polar_sync.signal.quality import QualityMonitor
from polar_sync.state import DeviceState, RecordingMode, StateMachine
from polar_sync.ui.widgets.control_bar import ControlBar
from polar_sync.ui.widgets.device_panel import DevicePanel
from polar_sync.ui.widgets.ecg_plot import ECGPlotWidget
from polar_sync.ui.widgets.hr_plot import HRPlotWidget
from polar_sync.ui.widgets.radar_panel import RadarPanel

_logger = logging.getLogger("polar_sync.ui.main_window")


class MainWindow(QMainWindow):
    """Polar-Radar-Sync main window."""

    def __init__(
        self,
        cfg: dict,
        state_machine: StateMachine,
        device_manager: DeviceManager,
        radar_monitor: RadarMonitor,
        controller: RecordingController,
    ):
        super().__init__()
        self._cfg = cfg
        self._sm = state_machine
        self._dm = device_manager
        self._radar = radar_monitor
        self._ctrl = controller

        self.setWindowTitle("Polar-Radar-Sync v2.0")
        self.setMinimumSize(1200, 800)
        self.resize(1400, 900)

        # Scanner
        self._scanner = DeviceScanner(timeout=10.0)

        # Quality monitors (added dynamically)
        self._quality: dict[str, QualityMonitor] = {}
        self._last_quality_log: dict[str, float] = {}

        # Per-device ECG/HR plot widgets (mac → widget)
        self._ecg_plots: dict[str, ECGPlotWidget] = {}
        self._hr_plots: dict[str, HRPlotWidget] = {}
        self._plot_device_map: dict[str, str] = {}  # mac → device name

        # Recording tracking
        self._rec_start_time: float | None = None

        # Build UI
        self._build_ui()

        # Connect signals
        self._connect_signals()

        # Load config devices into panel
        self._load_config_devices()

        # Refresh timer (20 Hz)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(50)
        self._tick_count = 0

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        # Control bar
        self._control_bar = ControlBar()
        self._control_bar.set_output_dir(self._cfg["storage"]["output_dir"])
        main_layout.addWidget(self._control_bar)

        # Middle section: Device Panel | Plots
        splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: Device panel
        self._device_panel = DevicePanel()
        self._device_panel.setMaximumWidth(320)
        self._device_panel.setMinimumWidth(250)
        splitter.addWidget(self._device_panel)

        # Right: ECG/HR plots
        self._plots_container = QWidget()
        self._plots_layout = QVBoxLayout(self._plots_container)
        self._plots_layout.setSpacing(4)
        self._plots_layout.setContentsMargins(0, 0, 0, 0)

        # Placeholder label
        self._no_device_label = QLabel(
            "No devices connected.\n"
            "Click 'Scan for Devices' to discover Polar H10 sensors.\n\n"
            "Shortcuts: SPACE=Action  A/B=Mode  R=Reset  X=Hard Reset  Q=Quit"
        )
        self._no_device_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._no_device_label.setStyleSheet(
            "color: #6C7086; font-size: 13px; padding: 40px;"
        )
        self._plots_layout.addWidget(self._no_device_label)

        splitter.addWidget(self._plots_container)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        main_layout.addWidget(splitter, stretch=5)

        # Radar panel with config info
        radar_cfg = self._cfg.get("radar", {})
        self._radar_panel = RadarPanel(
            bind_ip=radar_cfg.get("bind_ip", "0.0.0.0"),
            bind_port=radar_cfg.get("bind_port", 4098),
            dca1000_ip=radar_cfg.get("dca1000_ip", ""),
        )
        main_layout.addWidget(self._radar_panel)

        # Log console
        self._log_console = QTextEdit()
        self._log_console.setReadOnly(True)
        self._log_console.setMaximumHeight(150)
        self._log_console.setFont(QFont("Consolas", 10))
        main_layout.addWidget(self._log_console, stretch=1)

    # ------------------------------------------------------------------
    # Signal wiring
    # ------------------------------------------------------------------

    def _connect_signals(self) -> None:
        # Scanner (QueuedConnection: scanner emits from BLE thread)
        self._device_panel.scan_requested.connect(self._on_scan)
        self._scanner.scan_started.connect(
            lambda: self._device_panel.set_scanning(True),
            Qt.ConnectionType.QueuedConnection,
        )
        self._scanner.scan_finished.connect(
            self._on_scan_finished, Qt.ConnectionType.QueuedConnection,
        )
        self._scanner.scan_error.connect(
            lambda e: self._append_log(f"[SCAN] Error: {e}"),
            Qt.ConnectionType.QueuedConnection,
        )

        # Per-device connect/disconnect
        self._device_panel.connect_device.connect(self._on_device_connect)
        self._device_panel.disconnect_device.connect(self._on_device_disconnect)

        # Controller feedback
        self._ctrl.device_connected.connect(self._on_ctrl_device_connected)
        self._ctrl.device_streaming.connect(self._on_ctrl_device_streaming)
        self._ctrl.device_disconnected.connect(self._on_ctrl_device_disconnected)
        self._ctrl.device_failed.connect(self._on_ctrl_device_failed)

        # Control bar
        self._control_bar.arm_clicked.connect(self._on_arm)
        self._control_bar.rec_stop_clicked.connect(self._on_rec_stop)
        self._control_bar.soft_reset_clicked.connect(self._on_soft_reset)
        self._control_bar.hard_reset_clicked.connect(self._on_hard_reset)
        self._control_bar.mode_changed.connect(self._on_mode_change)
        self._control_bar.output_dir_changed.connect(self._on_output_dir_changed)

        # State
        self._ctrl.state_changed.connect(self._on_state_changed)
        self._ctrl.log.connect(self._append_log)
        self._ctrl.recording_started.connect(self._on_recording_started)
        self._ctrl.recording_stopped.connect(self._on_recording_stopped)

    # ------------------------------------------------------------------
    # Config devices
    # ------------------------------------------------------------------

    def _load_config_devices(self) -> None:
        """Pre-populate device panel with devices from config YAML."""
        devices = self._cfg.get("polar", {}).get("devices", [])
        for dev in devices:
            self._device_panel.add_config_device(dev["name"], dev["mac"])

    # ------------------------------------------------------------------
    # Scan
    # ------------------------------------------------------------------

    def _on_scan(self) -> None:
        if not self._scanner.is_scanning:
            self._scanner.start_scan()

    def _on_scan_finished(self, devices: list) -> None:
        self._device_panel.set_scanning(False)
        self._device_panel.update_devices(devices)
        self._append_log(f"[SCAN] Found {len(devices)} Polar device(s)")
        # Auto-add to DeviceManager so plots can be created on connect
        for dev in devices:
            self._dm.add_device(dev.mac, dev.name)

    # ------------------------------------------------------------------
    # Per-device connect / disconnect
    # ------------------------------------------------------------------

    def _on_device_connect(self, mac: str, name: str) -> None:
        self._device_panel.set_device_connecting(mac)
        self._ctrl.connect_device(mac, name)

    def _on_device_disconnect(self, mac: str, name: str) -> None:
        self._ctrl.disconnect_device(mac, name)

    # Controller feedback handlers
    def _on_ctrl_device_connected(self, mac: str) -> None:
        self._device_panel.set_device_connected(mac, True)

    def _on_ctrl_device_streaming(self, mac: str) -> None:
        self._device_panel.set_device_streaming(mac, True)
        # Create ECG/HR plot widgets for this device
        self._add_device_plots(mac)

    def _on_ctrl_device_disconnected(self, mac: str) -> None:
        self._device_panel.set_device_connected(mac, False)
        self._device_panel.set_device_streaming(mac, False)
        # Remove plots
        self._remove_device_plots(mac)

    def _on_ctrl_device_failed(self, mac: str, msg: str) -> None:
        self._device_panel.set_device_failed(mac, msg)

    # ------------------------------------------------------------------
    # Dynamic plot management
    # ------------------------------------------------------------------

    def _add_device_plots(self, mac: str) -> None:
        """Create ECG + HR plot widgets for a newly streaming device."""
        if mac in self._ecg_plots:
            return

        c = self._dm.get_by_mac(mac)
        if not c:
            return

        name = c.name
        self._plot_device_map[mac] = name

        # Add quality monitor
        self._quality[mac] = QualityMonitor(
            adc_resolution=self._cfg["polar"]["ecg_resolution"],
            min_rate=self._cfg["polar"]["stable_rate_min"],
        )

        # Hide placeholder
        if self._no_device_label.isVisible():
            self._no_device_label.hide()

        # Create plot column
        col = QWidget()
        col_layout = QVBoxLayout(col)
        col_layout.setContentsMargins(4, 0, 4, 0)
        col_layout.setSpacing(2)

        ecg = ECGPlotWidget(name, window_seconds=self._cfg["display"]["ecg_window_seconds"])
        hr = HRPlotWidget(name)
        col_layout.addWidget(ecg, stretch=4)
        col_layout.addWidget(hr, stretch=1)

        self._plots_layout.addWidget(col)
        self._ecg_plots[mac] = ecg
        self._hr_plots[mac] = hr

    def _remove_device_plots(self, mac: str) -> None:
        """Remove ECG + HR plot widgets for a disconnected device."""
        ecg = self._ecg_plots.pop(mac, None)
        self._hr_plots.pop(mac, None)
        self._plot_device_map.pop(mac, None)
        self._quality.pop(mac, None)

        if ecg:
            # Remove parent column widget
            parent = ecg.parentWidget()
            if parent:
                parent.setParent(None)
                parent.deleteLater()

        # Show placeholder if no devices
        if not self._ecg_plots and self._no_device_label:
            self._no_device_label.show()

    # ------------------------------------------------------------------
    # Control actions
    # ------------------------------------------------------------------

    def _on_arm(self) -> None:
        if self._sm.state == DeviceState.ARMED:
            self._ctrl.disarm()
        else:
            self._ctrl.arm()

    def _on_rec_stop(self) -> None:
        if self._sm.state == DeviceState.RECORDING:
            self._ctrl.stop_recording()
        elif self._sm.state == DeviceState.READY and self._ctrl.mode == RecordingMode.MANUAL:
            self._ctrl.start_recording()

    def _on_soft_reset(self) -> None:
        self._ctrl.soft_reset()

    def _on_hard_reset(self) -> None:
        self._ctrl.hard_reset()
        # Clear all device panel states
        for mac in self._device_panel.device_macs:
            self._device_panel.set_device_connected(mac, False)
            self._device_panel.set_device_streaming(mac, False)
        # Remove all plots
        for mac in list(self._ecg_plots.keys()):
            self._remove_device_plots(mac)

    def _on_mode_change(self, mode: RecordingMode) -> None:
        self._ctrl.mode = mode

    def _on_output_dir_changed(self, path: str) -> None:
        self._ctrl.output_dir = path
        save_user_config("storage.output_dir", path)

    # ------------------------------------------------------------------
    # State & signal handlers
    # ------------------------------------------------------------------

    def _on_state_changed(self, from_s: str, to_s: str) -> None:
        self._control_bar.update_state(DeviceState(to_s))

    def _on_recording_started(self, filename: str) -> None:
        self._rec_start_time = time.time()
        self._append_log(f">>> Recording started: {filename}")

    def _on_recording_stopped(self) -> None:
        if self._rec_start_time is not None:
            elapsed = time.time() - self._rec_start_time
            total = sum(
                c.buffer.ecg_samples_received for c in self._dm.collectors.values() if c.streaming
            )
            self._append_log(
                f">>> Recording saved: {elapsed:.1f}s, {total:,} samples "
                f"across {len(self._ecg_plots)} device(s)"
            )
            self._rec_start_time = None
        else:
            self._append_log(">>> Recording stopped")

    def _append_log(self, msg: str) -> None:
        from datetime import datetime
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_console.append(f"[{ts}] {msg}")
        cursor = self._log_console.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self._log_console.setTextCursor(cursor)

    # ------------------------------------------------------------------
    # Refresh tick (30 Hz)
    # ------------------------------------------------------------------

    def _tick(self) -> None:
        self._tick_count += 1
        do_quality = (self._tick_count % 5) == 0  # ~6Hz instead of 30Hz
        do_panel = (self._tick_count % 6) == 0    # ~5Hz for rate display

        # Update ECG/HR plots for each streaming device
        for mac, ecg_plot in list(self._ecg_plots.items()):
            c = self._dm.get_by_mac(mac)
            if not c or not c.streaming:
                continue

            # Single lock acquisition: snapshot replaces 3 separate calls
            t_ecg, v_ecg, t_hr, v_hr, rate = c.buffer.snapshot()
            ecg_plot.update_data(t_ecg, v_ecg)

            # Skip HR update if no new data (~1Hz vs 130Hz ECG)
            hr_plot = self._hr_plots.get(mac)
            if hr_plot and len(v_hr) > 0:
                hr_plot.update_data(t_hr, v_hr)

            # Throttled device panel rate update
            if do_panel:
                self._device_panel.set_device_streaming(mac, True, rate)

            # Throttled quality checks
            if do_quality and self._sm.state in (
                DeviceState.READY, DeviceState.ARMED, DeviceState.RECORDING,
            ):
                qm = self._quality.get(mac)
                if qm:
                    recent = v_ecg[-50:].tolist() if len(v_ecg) >= 50 else None
                    report = qm.check(recent, rate)
                    ecg_plot.update_quality(report.level)
                    if report.level != "good":
                        now = time.time()
                        if now - self._last_quality_log.get(mac, 0) > 5.0:
                            name = self._plot_device_map.get(mac, mac)
                            self._append_log(f"[WARN] {name}: {report.message}")
                            self._last_quality_log[mac] = now

        # Update radar panel
        if do_panel:
            self._radar_panel.update_status(
                self._radar.is_listening(),
                self._radar.is_magic_detected(),
                self._radar.get_rate(),
            )

        # Recording progress (throttled)
        if do_panel and self._sm.state == DeviceState.RECORDING and self._rec_start_time is not None:
            elapsed = time.time() - self._rec_start_time
            total = sum(
                c.buffer.ecg_samples_received for c in self._dm.collectors.values() if c.streaming
            )
            self._control_bar.update_recording_info(elapsed, total)

        # WARMUP stability check
        if self._sm.state == DeviceState.WARMUP:
            self._ctrl.check_warmup_stability()

    # ------------------------------------------------------------------
    # Keyboard shortcuts
    # ------------------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        key = event.key()
        if key == Qt.Key.Key_Space:
            self._space_action()
        elif key == Qt.Key.Key_A:
            self._control_bar.set_mode(RecordingMode.MANUAL)
        elif key == Qt.Key.Key_B:
            self._control_bar.set_mode(RecordingMode.SYNC)
        elif key == Qt.Key.Key_R:
            self._on_soft_reset()
        elif key == Qt.Key.Key_X:
            self._on_hard_reset()
        elif key in (Qt.Key.Key_Q, Qt.Key.Key_Escape):
            self.close()
        else:
            super().keyPressEvent(event)

    def _space_action(self) -> None:
        state = self._sm.state
        if state == DeviceState.READY and self._ctrl.mode == RecordingMode.SYNC:
            self._on_arm()
        elif state == DeviceState.ARMED:
            self._ctrl.disarm()
        elif state == DeviceState.READY and self._ctrl.mode == RecordingMode.MANUAL:
            self._ctrl.start_recording()
        elif state == DeviceState.RECORDING:
            self._ctrl.stop_recording()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._ctrl.hard_reset()
        self._radar.stop()
        # Verify all non-daemon threads are gone
        import threading
        alive = [t.name for t in threading.enumerate() if t is not threading.main_thread() and not t.daemon]
        if alive:
            _logger.warning("Non-daemon threads still alive on close: %s", alive)
        super().closeEvent(event)
