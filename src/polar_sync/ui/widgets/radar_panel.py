"""Radar status panel widget."""

from __future__ import annotations

from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel


class RadarPanel(QFrame):
    """Compact radar status display: listening state, magic detected, packet rate, config."""

    def __init__(
        self,
        bind_ip: str = "0.0.0.0",
        bind_port: int = 4098,
        dca1000_ip: str = "",
        parent=None,
    ):
        super().__init__(parent)
        self.setFrameStyle(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            "RadarPanel { border: 1px solid #45475A; border-radius: 4px; }"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)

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

        # Config info
        cfg_text = f"{bind_ip}:{bind_port}"
        if dca1000_ip:
            cfg_text += f"  ←  DCA1000 {dca1000_ip}"
        self._cfg_label = QLabel(cfg_text)
        self._cfg_label.setStyleSheet("color: #6C7086; font-size: 10px;")
        layout.addWidget(self._cfg_label)

    def update_status(self, listening: bool, magic_detected: bool, rate: float) -> None:
        if magic_detected:
            color = "#A6E3A1"
            text = "RADAR: TRIGGER DETECTED"
        elif listening:
            color = "#F9E2AF"
            text = "RADAR: listening..."
        else:
            color = "#6C7086"
            text = "RADAR: idle"

        self._dot.setStyleSheet(f"color: {color}; font-size: 16px;")
        self._label.setText(text)
        self._rate_label.setText(f"{rate:.0f} pkt/s")
