"""Control bar widget — mode selector, action buttons, path selector."""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
)

from polar_sync.state import DeviceState, RecordingMode

_MODE_STYLE = """
    QPushButton {{
        background-color: {bg};
        border: 1px solid {border};
        border-radius: 4px;
        padding: 6px 14px;
        min-height: 28px;
        font-weight: bold;
        color: {fg};
    }}
"""


class ControlBar(QGroupBox):
    """
    Top control bar with mode switch, action buttons, and path selector.

    Signals
    -------
    arm_clicked
    rec_stop_clicked
    soft_reset_clicked
    hard_reset_clicked
    mode_changed : (RecordingMode,)
    output_dir_changed : (str,)
    """

    arm_clicked = pyqtSignal()
    rec_stop_clicked = pyqtSignal()
    soft_reset_clicked = pyqtSignal()
    hard_reset_clicked = pyqtSignal()
    mode_changed = pyqtSignal(object)
    output_dir_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__("Controls")
        self._state = DeviceState.SCANNING
        self._mode = RecordingMode.SYNC

        layout = QHBoxLayout(self)

        # Mode buttons with checked-state styling
        self._btn_manual = QPushButton("A: Manual")
        self._btn_manual.setCheckable(True)
        self._btn_manual.setToolTip("Mode A: Manual REC/STOP control")
        self._btn_manual.clicked.connect(lambda: self._set_mode(RecordingMode.MANUAL))
        layout.addWidget(self._btn_manual)

        self._btn_sync = QPushButton("B: Sync")
        self._btn_sync.setCheckable(True)
        self._btn_sync.setChecked(True)
        self._btn_sync.setToolTip("Mode B: ARM → radar trigger → auto record")
        self._btn_sync.clicked.connect(lambda: self._set_mode(RecordingMode.SYNC))
        layout.addWidget(self._btn_sync)

        layout.addWidget(self._sep())

        # Action buttons
        self._btn_arm = QPushButton("ARM")
        self._btn_arm.clicked.connect(self.arm_clicked.emit)
        layout.addWidget(self._btn_arm)

        self._btn_rec = QPushButton("REC")
        self._btn_rec.clicked.connect(self.rec_stop_clicked.emit)
        layout.addWidget(self._btn_rec)

        layout.addWidget(self._sep())

        # Reset buttons
        self._btn_soft = QPushButton("Reset Signal")
        self._btn_soft.setToolTip("Clear waveforms, keep connection (R)")
        self._btn_soft.clicked.connect(self.soft_reset_clicked.emit)
        layout.addWidget(self._btn_soft)

        self._btn_hard = QPushButton("Reset Device")
        self._btn_hard.setToolTip("Disconnect all, return to scanning (X)")
        self._btn_hard.setStyleSheet("QPushButton { color: #F38BA8; }")
        self._btn_hard.clicked.connect(self.hard_reset_clicked.emit)
        layout.addWidget(self._btn_hard)

        layout.addStretch()

        # Output path (single-row inline)
        path_label = QLabel("Output:")
        path_label.setStyleSheet("font-size: 11px; color: #A6ADC8;")
        layout.addWidget(path_label)

        self._path_edit = QLineEdit()
        self._path_edit.setPlaceholderText("Select output directory...")
        self._path_edit.setMinimumWidth(200)
        self._path_edit.setMaximumWidth(300)
        self._path_edit.textChanged.connect(self.output_dir_changed.emit)
        layout.addWidget(self._path_edit)

        self._btn_browse = QPushButton("...")
        self._btn_browse.setMaximumWidth(36)
        self._btn_browse.setToolTip("Browse for output directory")
        self._btn_browse.clicked.connect(self._browse)
        layout.addWidget(self._btn_browse)

        layout.addWidget(self._sep())

        # State badge
        self._state_label = QLabel("SCANNING")
        self._state_label.setStyleSheet(
            "font-weight: bold; font-size: 13px; padding: 4px 10px;"
            "border-radius: 4px; background: #6C7086; color: #1E1E2E;"
        )
        layout.addWidget(self._state_label)

        # Recording info group
        self._rec_timer_label = QLabel("")
        self._rec_timer_label.setStyleSheet("font-weight: bold; font-size: 12px; color: #A6E3A1;")
        self._rec_timer_label.hide()
        layout.addWidget(self._rec_timer_label)

        self._rec_info_label = QLabel("")
        self._rec_info_label.setStyleSheet("font-size: 10px; color: #A6ADC8;")
        self._rec_info_label.hide()
        layout.addWidget(self._rec_info_label)

    def set_output_dir(self, path: str) -> None:
        self._path_edit.setText(path)

    def _update_mode_buttons(self) -> None:
        checked_bg = "#45475A"
        checked_border = "#89B4FA"
        unchecked_bg = "#313244"
        unchecked_border = "#45475A"

        if self._mode == RecordingMode.MANUAL:
            self._btn_manual.setStyleSheet(
                _MODE_STYLE.format(bg=checked_bg, border=checked_border, fg="#CDD6F4")
            )
            self._btn_sync.setStyleSheet(
                _MODE_STYLE.format(bg=unchecked_bg, border=unchecked_border, fg="#A6ADC8")
            )
        else:
            self._btn_sync.setStyleSheet(
                _MODE_STYLE.format(bg=checked_bg, border=checked_border, fg="#CDD6F4")
            )
            self._btn_manual.setStyleSheet(
                _MODE_STYLE.format(bg=unchecked_bg, border=unchecked_border, fg="#A6ADC8")
            )

    def update_state(self, state: DeviceState) -> None:
        """Update button enabled states and colors based on current device state."""
        self._state = state
        colors = {
            DeviceState.SCANNING: "#6C7086",
            DeviceState.WARMUP: "#CBA6F7",
            DeviceState.READY: "#89B4FA",
            DeviceState.ARMED: "#F9E2AF",
            DeviceState.RECORDING: "#A6E3A1",
        }
        color = colors.get(state, "#6C7086")
        self._state_label.setText(state.value.upper())
        self._state_label.setStyleSheet(
            f"font-weight: bold; font-size: 13px; padding: 4px 10px;"
            f"border-radius: 4px; background: {color}; color: #1E1E2E;"
        )

        is_scanning = state == DeviceState.SCANNING
        is_ready = state == DeviceState.READY
        is_armed = state == DeviceState.ARMED
        is_recording = state == DeviceState.RECORDING
        is_warmup = state == DeviceState.WARMUP

        self._btn_arm.setEnabled(is_ready and self._mode == RecordingMode.SYNC)
        self._btn_rec.setEnabled(
            (is_ready and self._mode == RecordingMode.MANUAL) or is_recording
        )
        self._btn_soft.setEnabled(is_ready or is_armed or is_warmup)
        self._btn_hard.setEnabled(not is_scanning)

        if is_recording:
            self._btn_rec.setText("STOP")
            self._btn_rec.setStyleSheet("QPushButton { color: #F38BA8; }")
        else:
            self._btn_rec.setText("REC")
            self._btn_rec.setStyleSheet("")

        if is_armed:
            self._btn_arm.setText("DISARM")
        else:
            self._btn_arm.setText("ARM")

        if is_recording:
            self._rec_timer_label.show()
            self._rec_info_label.show()
        else:
            self._rec_timer_label.hide()
            self._rec_info_label.hide()
            self._rec_timer_label.setText("")
            self._rec_info_label.setText("")

    @staticmethod
    def _sep() -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.Shape.VLine)
        f.setStyleSheet("color: #45475A;")
        return f

    def set_mode(self, mode: RecordingMode) -> None:
        self._set_mode(mode)

    def _set_mode(self, mode: RecordingMode) -> None:
        self._mode = mode
        self._btn_manual.setChecked(mode == RecordingMode.MANUAL)
        self._btn_sync.setChecked(mode == RecordingMode.SYNC)
        self._update_mode_buttons()
        self.mode_changed.emit(mode)
        self.update_state(self._state)

    def update_recording_info(self, elapsed_s: float, sample_count: int) -> None:
        h = int(elapsed_s // 3600)
        m = int((elapsed_s % 3600) // 60)
        s = int(elapsed_s % 60)
        self._rec_timer_label.setText(f"REC {h:02d}:{m:02d}:{s:02d}")
        self._rec_info_label.setText(f"{sample_count:,} samples")

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if path:
            self._path_edit.setText(path)
