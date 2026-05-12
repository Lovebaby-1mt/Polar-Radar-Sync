"""Radar status panel widget."""

from __future__ import annotations

from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel, QFrame
from PyQt6.QtCore import Qt


class RadarPanel(QFrame):
    """Compact radar status display: listening state, magic detected, packet rate."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameStyle(QFrame.Shape.StyledPanel)
        self.setObjectName("radarPanel")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)

        self._dot = QLabel("●")
        self._dot.setFixedWidth(20)
        self._dot.setStyleSheet("color: #6C7086; font-size: 16px;")
        layout.addWidget(self._dot)

        self._label = QLabel("RADAR: idle")
        self._label.setStyleSheet("font-weight: bold;")
        layout.addWidget(self._label)

        self._rate_label = QLabel("0 pkt/s")
        self._rate_label.setStyleSheet("color: #A6ADC8;")
        layout.addWidget(self._rate_label)

        layout.addStretch()

    def update_status(self, listening: bool, magic_detected: bool, rate: float) -> None:
        if magic_detected:
            color = "#A6E3A1"  # green
            text = "RADAR: TRIGGER DETECTED"
        elif listening:
            color = "#F9E2AF"  # yellow
            text = "RADAR: listening..."
        else:
            color = "#6C7086"  # grey
            text = "RADAR: idle"

        self._dot.setStyleSheet(f"color: {color}; font-size: 16px;")
        self._label.setText(text)
        self._rate_label.setText(f"{rate:.0f} pkt/s")
