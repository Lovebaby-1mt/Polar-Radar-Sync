"""Control bar widget — mode selector, action buttons, path selector."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QLabel,
    QFileDialog, QGroupBox, QLineEdit, QFrame,
)
from PyQt6.QtCore import pyqtSignal, Qt

from polar_sync.state import DeviceState, RecordingMode


class ControlBar(QGroupBox):
    """
    Top control bar with mode switch, action buttons, and path selector.

    Signals
    -------
    connect_clicked
    arm_clicked
    rec_stop_clicked
    soft_reset_clicked
    hard_reset_clicked
    mode_changed : (RecordingMode,)
    output_dir_changed : (str,)
    """

    connect_clicked = pyqtSignal()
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

        # Mode buttons
        self._btn_manual = QPushButton("Mode A: Manual")
        self._btn_manual.setCheckable(True)
        self._btn_manual.clicked.connect(lambda: self._set_mode(RecordingMode.MANUAL))
        layout.addWidget(self._btn_manual)

        self._btn_sync = QPushButton("Mode B: Sync")
        self._btn_sync.setCheckable(True)
        self._btn_sync.setChecked(True)
        self._btn_sync.clicked.connect(lambda: self._set_mode(RecordingMode.SYNC))
        layout.addWidget(self._btn_sync)

        layout.addWidget(self._sep())

        # Action buttons
        self._btn_connect = QPushButton("Connect")
        self._btn_connect.clicked.connect(self.connect_clicked.emit)
        layout.addWidget(self._btn_connect)

        self._btn_arm = QPushButton("ARM")
        self._btn_arm.clicked.connect(self.arm_clicked.emit)
        layout.addWidget(self._btn_arm)

        self._btn_rec = QPushButton("REC")
        self._btn_rec.clicked.connect(self.rec_stop_clicked.emit)
        layout.addWidget(self._btn_rec)

        layout.addWidget(self._sep())

        # Reset buttons
        self._btn_soft = QPushButton("Reset Signal")
        self._btn_soft.setToolTip("Clear waveforms, keep connection")
        self._btn_soft.clicked.connect(self.soft_reset_clicked.emit)
        layout.addWidget(self._btn_soft)

        self._btn_hard = QPushButton("Reset Device")
        self._btn_hard.setToolTip("Disconnect all, return to scanning")
        self._btn_hard.setStyleSheet("QPushButton { color: #F38BA8; }")
        self._btn_hard.clicked.connect(self.hard_reset_clicked.emit)
        layout.addWidget(self._btn_hard)

        layout.addStretch()

        # Output path
        path_layout = QVBoxLayout()
        path_label = QLabel("Output:")
        path_label.setStyleSheet("font-size: 10px;")
        path_layout.addWidget(path_label)

        path_row = QHBoxLayout()
        self._path_edit = QLineEdit()
        self._path_edit.setPlaceholderText("Select output directory...")
        self._path_edit.setMinimumWidth(200)
        self._path_edit.textChanged.connect(self.output_dir_changed.emit)
        path_row.addWidget(self._path_edit)

        self._btn_browse = QPushButton("...")
        self._btn_browse.setMaximumWidth(40)
        self._btn_browse.clicked.connect(self._browse)
        path_row.addWidget(self._btn_browse)
        path_layout.addLayout(path_row)
        layout.addLayout(path_layout)

        # State label
        self._state_label = QLabel("SCANNING")
        self._state_label.setStyleSheet(
            "font-weight: bold; font-size: 13px; padding: 4px 10px;"
            "border-radius: 4px; background: #6C7086;"
        )
        layout.addWidget(self._state_label)

    def set_output_dir(self, path: str) -> None:
        self._path_edit.setText(path)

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

        # Button states
        is_scanning = state == DeviceState.SCANNING
        is_ready = state == DeviceState.READY
        is_armed = state == DeviceState.ARMED
        is_recording = state == DeviceState.RECORDING
        is_warmup = state == DeviceState.WARMUP

        self._btn_connect.setEnabled(is_scanning or is_ready or is_warmup)
        self._btn_arm.setEnabled(is_ready and self._mode == RecordingMode.SYNC)
        self._btn_rec.setEnabled(
            (is_ready and self._mode == RecordingMode.MANUAL) or is_recording
        )
        self._btn_soft.setEnabled(is_ready or is_armed or is_warmup)
        self._btn_hard.setEnabled(not is_scanning)

        # REC/STOP text
        if is_recording:
            self._btn_rec.setText("STOP")
            self._btn_rec.setStyleSheet("QPushButton { color: #F38BA8; }")
        else:
            self._btn_rec.setText("REC")
            self._btn_rec.setStyleSheet("")

        # ARM/DISARM text
        if is_armed:
            self._btn_arm.setText("DISARM")
        else:
            self._btn_arm.setText("ARM")

    @staticmethod
    def _sep() -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.Shape.VLine)
        f.setStyleSheet("color: #45475A;")
        return f

    def set_mode(self, mode: RecordingMode) -> None:
        """Public method for programmatic mode switching."""
        self._set_mode(mode)

    def _set_mode(self, mode: RecordingMode) -> None:
        self._mode = mode
        self._btn_manual.setChecked(mode == RecordingMode.MANUAL)
        self._btn_sync.setChecked(mode == RecordingMode.SYNC)
        self.mode_changed.emit(mode)
        self.update_state(self._state)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if path:
            self._path_edit.setText(path)
