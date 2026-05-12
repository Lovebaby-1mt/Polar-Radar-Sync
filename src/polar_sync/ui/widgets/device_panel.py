"""
Device list panel — shows scanned devices with per-device connect/disconnect.

Layout::

    ┌─ Devices ──────────────────────────────────┐
    │ [Scan for Devices]  scanning...            │
    │                                             │
    │ ☐ Polar H10 (24:AC:AC:0B:D6:5E) -45dBm    │
    │   [Connect]   status: disconnected          │
    │                                             │
    │ ☑ Polar H10 (A0:B1:C2:D3:E4:F5) -52dBm    │
    │   [Disconnect]  status: streaming  130Hz    │
    └─────────────────────────────────────────────┘
"""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from polar_sync.devices.scanner import ScannedDevice


class DeviceCard(QFrame):
    """
    Single device card in the device panel.

    Signals
    -------
    connect_requested : (mac, name)
    disconnect_requested : (mac, name)
    """

    connect_requested = pyqtSignal(str, str)   # mac, name
    disconnect_requested = pyqtSignal(str, str)

    def __init__(self, scanned: ScannedDevice, parent=None):
        super().__init__(parent)
        self.mac = scanned.mac
        self.device_name = scanned.name
        self._connected = False
        self._streaming = False

        self.setFrameStyle(QFrame.Shape.StyledPanel)
        self.setStyleSheet("DeviceCard { border: 1px solid #45475A; border-radius: 4px; padding: 4px; }")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(4)

        # Header: name + RSSI
        header = QHBoxLayout()
        self._name_label = QLabel(f"<b>{scanned.name}</b>")
        header.addWidget(self._name_label)
        header.addStretch()
        self._rssi_label = QLabel(f"{scanned.rssi} dBm")
        self._rssi_label.setStyleSheet("color: #A6ADC8; font-size: 11px;")
        header.addWidget(self._rssi_label)
        layout.addLayout(header)

        # MAC address
        self._mac_label = QLabel(scanned.mac)
        self._mac_label.setStyleSheet("color: #6C7086; font-size: 10px;")
        layout.addWidget(self._mac_label)

        # Status + action button
        action_row = QHBoxLayout()
        self._status_label = QLabel("disconnected")
        self._status_label.setStyleSheet("color: #6C7086; font-size: 11px;")
        action_row.addWidget(self._status_label)
        action_row.addStretch()

        self._btn_action = QPushButton("Connect")
        self._btn_action.setMaximumWidth(90)
        self._btn_action.clicked.connect(self._on_action)
        action_row.addWidget(self._btn_action)
        layout.addLayout(action_row)

    def set_connected(self, connected: bool) -> None:
        self._connected = connected
        if connected:
            self._status_label.setText("connected")
            self._status_label.setStyleSheet("color: #89B4FA; font-size: 11px;")
            self._btn_action.setText("Disconnect")
            self._btn_action.setStyleSheet("QPushButton { color: #F38BA8; }")
        else:
            self._streaming = False
            self._status_label.setText("disconnected")
            self._status_label.setStyleSheet("color: #6C7086; font-size: 11px;")
            self._btn_action.setText("Connect")
            self._btn_action.setStyleSheet("")

    def set_streaming(self, streaming: bool, rate: float = 0.0) -> None:
        self._streaming = streaming
        if streaming:
            self._status_label.setText(f"streaming  {rate:.0f} Hz")
            self._status_label.setStyleSheet("color: #A6E3A1; font-size: 11px;")
        elif self._connected:
            self._status_label.setText("connected")
            self._status_label.setStyleSheet("color: #89B4FA; font-size: 11px;")

    def set_connecting(self) -> None:
        self._status_label.setText("connecting...")
        self._status_label.setStyleSheet("color: #F9E2AF; font-size: 11px;")
        self._btn_action.setEnabled(False)

    def set_action_enabled(self, enabled: bool) -> None:
        self._btn_action.setEnabled(enabled)

    def _on_action(self) -> None:
        if self._connected or self._streaming:
            self.disconnect_requested.emit(self.mac, self.device_name)
        else:
            self.connect_requested.emit(self.mac, self.device_name)


class DevicePanel(QGroupBox):
    """
    Device discovery and management panel.

    Signals
    -------
    scan_requested : ()
    connect_device : (mac, name)
    disconnect_device : (mac, name)
    """

    scan_requested = pyqtSignal()
    connect_device = pyqtSignal(str, str)    # mac, name
    disconnect_device = pyqtSignal(str, str)  # mac, name

    def __init__(self, parent=None):
        super().__init__("Devices")
        self._cards: dict[str, DeviceCard] = {}  # mac → card

        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        # Scan button row
        scan_row = QHBoxLayout()
        self._btn_scan = QPushButton("Scan for Devices")
        self._btn_scan.clicked.connect(self._on_scan)
        scan_row.addWidget(self._btn_scan)
        self._scan_status = QLabel("")
        self._scan_status.setStyleSheet("color: #A6ADC8; font-size: 11px;")
        scan_row.addWidget(self._scan_status)
        scan_row.addStretch()
        layout.addLayout(scan_row)

        # Device cards container
        self._cards_layout = QVBoxLayout()
        self._cards_layout.setSpacing(6)
        layout.addLayout(self._cards_layout)

        layout.addStretch()

    @property
    def device_macs(self) -> list[str]:
        return list(self._cards.keys())

    def get_card(self, mac: str) -> DeviceCard | None:
        return self._cards.get(mac)

    # ------------------------------------------------------------------
    # Scan results
    # ------------------------------------------------------------------

    def set_scanning(self, scanning: bool) -> None:
        self._btn_scan.setEnabled(not scanning)
        self._scan_status.setText("Scanning..." if scanning else "")

    def update_devices(self, devices: list[ScannedDevice]) -> None:
        """
        Update device list from scan results.
        Preserves state of already-known devices.
        """
        self._scan_status.setText(f"Found {len(devices)} Polar device(s)")

        existing_macs = set(self._cards.keys())

        # Add new devices
        for dev in devices:
            if dev.mac not in existing_macs:
                card = DeviceCard(dev)
                card.connect_requested.connect(self.connect_device.emit)
                card.disconnect_requested.connect(self.disconnect_device.emit)
                self._cards_layout.addWidget(card)
                self._cards[dev.mac] = card
            else:
                # Update RSSI for existing card
                card = self._cards[dev.mac]
                card._rssi_label.setText(f"{dev.rssi} dBm")

        # Remove devices that disappeared (optional: keep them grayed out instead)
        # For now, we keep all cards even if they disappear from scan

    # ------------------------------------------------------------------
    # Per-device state updates
    # ------------------------------------------------------------------

    def set_device_connected(self, mac: str, connected: bool) -> None:
        card = self._cards.get(mac)
        if card:
            card.set_connected(connected)
            card.set_action_enabled(True)

    def set_device_streaming(self, mac: str, streaming: bool, rate: float = 0.0) -> None:
        card = self._cards.get(mac)
        if card:
            card.set_streaming(streaming, rate)

    def set_device_connecting(self, mac: str) -> None:
        card = self._cards.get(mac)
        if card:
            card.set_connecting()

    def set_device_failed(self, mac: str, msg: str = "") -> None:
        card = self._cards.get(mac)
        if card:
            card._status_label.setText(f"failed: {msg}" if msg else "failed")
            card._status_label.setStyleSheet("color: #F38BA8; font-size: 11px;")
            card._btn_action.setText("Retry")
            card._btn_action.setStyleSheet("")
            card.set_action_enabled(True)

    # ------------------------------------------------------------------
    # Add device manually (from config)
    # ------------------------------------------------------------------

    def add_config_device(self, name: str, mac: str) -> None:
        """Add a device from config file (not discovered via scan)."""
        if mac in self._cards:
            return
        dev = ScannedDevice(name=name, mac=mac, rssi=0, is_polar=True)
        card = DeviceCard(dev)
        card._rssi_label.setText("-- dBm")
        card.connect_requested.connect(self.connect_device.emit)
        card.disconnect_requested.connect(self.disconnect_device.emit)
        self._cards_layout.addWidget(card)
        self._cards[mac] = card

    def _on_scan(self) -> None:
        self.scan_requested.emit()
