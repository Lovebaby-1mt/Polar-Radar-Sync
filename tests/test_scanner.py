"""Tests for DeviceScanner — mock bleak."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from polar_sync.devices.scanner import POLAR_SERVICE_UUID, DeviceScanner, ScannedDevice


def _make_ble_device(addr: str, name: str):
    """Create a mock bleak BLEDevice."""
    dev = MagicMock()
    dev.name = name
    return dev


def _make_adv_data(name: str, rssi: int, service_uuids: list[str] | None = None):
    """Create a mock advertisement data."""
    adv = MagicMock()
    adv.local_name = name
    adv.rssi = rssi
    adv.service_uuids = service_uuids
    return adv


class TestScannedDevice:
    def test_fields(self):
        d = ScannedDevice(name="Polar H10", mac="AA:BB:CC:DD:EE:FF", rssi=-60, is_polar=True)
        assert d.name == "Polar H10"
        assert d.is_polar


class TestDeviceScanner:
    def test_initial_state(self):
        s = DeviceScanner(timeout=5.0)
        assert not s.is_scanning

    @pytest.mark.parametrize("uuids,name,expected", [
        ([POLAR_SERVICE_UUID], "SomeDevice", True),
        (None, "Polar H10 ABC", True),
        ([], "Other Device", False),
        (["00001234-0000-1000-8000-00805f9b34fb"], "OtherBLE", False),
    ])
    @pytest.mark.asyncio
    async def test_polar_identification(self, uuids, name, expected):
        """Test that Polar devices are correctly identified by UUID or name."""
        scanner = DeviceScanner(timeout=1.0)
        dev = _make_ble_device("AA:BB:CC:DD:EE:FF", name)
        adv = _make_adv_data(name, -60, uuids)

        # BleakScanner is imported inside _do_scan, so patch bleak.BleakScanner
        with patch("bleak.BleakScanner") as mock_scanner:
            mock_scanner.discover = AsyncMock(return_value={
                "AA:BB:CC:DD:EE:FF": (dev, adv),
            })
            results = await scanner._do_scan()
            if expected:
                assert len(results) == 1
                assert results[0].is_polar
            else:
                assert len(results) == 0

    @pytest.mark.asyncio
    async def test_rssi_sorting(self):
        """Devices should be sorted by RSSI (strongest first)."""
        scanner = DeviceScanner(timeout=1.0)
        dev1 = _make_ble_device("A1", "Polar H10 1")
        adv1 = _make_adv_data("Polar H10 1", -70, [POLAR_SERVICE_UUID])
        dev2 = _make_ble_device("A2", "Polar H10 2")
        adv2 = _make_adv_data("Polar H10 2", -50, [POLAR_SERVICE_UUID])

        with patch("bleak.BleakScanner") as mock_scanner:
            mock_scanner.discover = AsyncMock(return_value={
                "A1": (dev1, adv1),
                "A2": (dev2, adv2),
            })
            results = await scanner._do_scan()
            assert results[0].rssi == -50
            assert results[1].rssi == -70
