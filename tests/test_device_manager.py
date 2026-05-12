"""Tests for DeviceManager and PolarCollector."""

from __future__ import annotations

from unittest.mock import MagicMock

from polar_sync.devices.polar import PolarCollector


class TestPolarCollector:
    """Tests for single PolarCollector instance."""

    def test_initial_state(self):
        c = PolarCollector(name="Dev1", mac="AA:BB:CC:DD:EE:FF")
        assert c.name == "Dev1"
        assert c.mac == "AA:BB:CC:DD:EE:FF"
        assert not c.connected
        assert not c.streaming
        assert c.buffer is not None

    def test_connected_event(self):
        c = PolarCollector(name="Dev1", mac="AA:BB:CC:DD:EE:FF")
        c.connected = True
        assert c.connected
        c.connected = False
        assert not c.connected

    def test_streaming_event(self):
        c = PolarCollector(name="Dev1", mac="AA:BB:CC:DD:EE:FF")
        c.streaming = True
        assert c.streaming
        c.streaming = False
        assert not c.streaming

    def test_start_loop_creates_thread(self):
        c = PolarCollector(name="Dev1", mac="AA:BB:CC:DD:EE:FF")
        c.start_loop()
        assert c._loop is not None
        assert c._thread is not None
        assert c._thread.is_alive()
        c.stop_loop()

    def test_stop_loop_cleans_up(self):
        c = PolarCollector(name="Dev1", mac="AA:BB:CC:DD:EE:FF")
        c.start_loop()
        c.stop_loop()
        assert not c._thread.is_alive()

    def test_connect_without_loop_returns_false(self):
        c = PolarCollector(name="Dev1", mac="AA:BB:CC:DD:EE:FF")
        assert c.connect() is False

    def test_ecg_callback_pushes_buffer(self):
        c = PolarCollector(name="Dev1", mac="AA:BB:CC:DD:EE:FF")
        mock_data = MagicMock()
        mock_data.data = [100, 200, 300]
        c._ecg_cb(mock_data)
        _t, v = c.buffer.get_ecg_arrays()
        assert len(v) == 3

    def test_hr_callback_pushes_buffer(self):
        c = PolarCollector(name="Dev1", mac="AA:BB:CC:DD:EE:FF")
        mock_data = MagicMock()
        mock_data.heartrate = 72
        mock_data.rr_intervals = [800, 810]
        c._hr_cb(mock_data)
        _t, v = c.buffer.get_hr_arrays()
        assert len(v) == 1
        assert v[0] == 72.0

    def test_hr_callback_no_rr(self):
        c = PolarCollector(name="Dev1", mac="AA:BB:CC:DD:EE:FF")
        mock_data = MagicMock()
        mock_data.heartrate = 80
        mock_data.rr_intervals = None
        c._hr_cb(mock_data)
        _t, v = c.buffer.get_hr_arrays()
        assert len(v) == 1


class TestDeviceManager:
    """Tests for DeviceManager."""

    def test_add_device(self, device_manager):
        c = device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        assert c.name == "Dev1"
        assert c.mac == "AA:BB:CC:DD:EE:FF"
        assert "AA:BB:CC:DD:EE:FF" in device_manager.collectors

    def test_add_device_idempotent(self, device_manager):
        c1 = device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        c2 = device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        assert c1 is c2

    def test_remove_device(self, device_manager):
        device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.remove_device("AA:BB:CC:DD:EE:FF")
        assert "AA:BB:CC:DD:EE:FF" not in device_manager.collectors

    def test_remove_nonexistent(self, device_manager):
        device_manager.remove_device("FF:EE:DD:CC:BB:AA")  # no error

    def test_get_by_mac(self, device_manager):
        device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        c = device_manager.get_by_mac("AA:BB:CC:DD:EE:FF")
        assert c is not None
        assert c.name == "Dev1"

    def test_get_by_name(self, device_manager):
        device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        c = device_manager.get_by_name("Dev1")
        assert c is not None
        assert c.mac == "AA:BB:CC:DD:EE:FF"

    def test_device_names(self, device_manager):
        device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        device_manager.add_device("11:22:33:44:55:66", "Dev2")
        assert set(device_manager.device_names) == {"Dev1", "Dev2"}

    def test_all_buffers(self, device_manager):
        device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        bufs = device_manager.all_buffers
        assert "Dev1" in bufs

    def test_is_device_connected(self, device_manager):
        device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        assert not device_manager.is_device_connected("AA:BB:CC:DD:EE:FF")

    def test_is_device_streaming(self, device_manager):
        device_manager.add_device("AA:BB:CC:DD:EE:FF", "Dev1")
        assert not device_manager.is_device_streaming("AA:BB:CC:DD:EE:FF")
