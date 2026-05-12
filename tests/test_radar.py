"""Tests for RadarMonitor — uses localhost UDP loopback."""

from __future__ import annotations

import socket
import time

import pytest

from polar_sync.devices.radar import RadarMonitor

MAGIC_WORD = bytes.fromhex("0201040306050807")


@pytest.fixture
def radar():
    """RadarMonitor bound to a random available port."""
    # Find a free port
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    r = RadarMonitor(bind_ip="127.0.0.1", bind_port=port, stop_timeout=0.3)
    yield r
    r.stop()


def _send_udp(port: int, data: bytes, count: int = 1) -> None:
    """Send UDP packets to localhost."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        for _ in range(count):
            s.sendto(data, ("127.0.0.1", port))


class TestRadarLifecycle:
    def test_start_stop(self, radar):
        radar.start()
        assert radar._running
        radar.stop()
        assert not radar._running

    def test_arm_binds_socket(self, radar):
        radar._listen_only_when_armed = True
        radar.start()
        assert not radar.listening
        radar.arm()
        time.sleep(0.2)
        assert radar.listening
        radar.stop()

    def test_disarm_closes_socket(self, radar):
        radar._listen_only_when_armed = True
        radar.start()
        radar.arm()
        time.sleep(0.2)
        assert radar.listening
        radar.disarm()
        time.sleep(0.2)
        assert not radar.listening
        radar.stop()


class TestMagicWordDetection:
    def test_magic_word_detected(self, radar):
        radar._listen_only_when_armed = False
        radar.start()
        time.sleep(0.3)
        _send_udp(radar._bind_port, MAGIC_WORD)
        time.sleep(0.3)
        assert radar.is_magic_detected()
        radar.stop()

    def test_non_magic_ignored(self, radar):
        radar._listen_only_when_armed = False
        radar.start()
        time.sleep(0.3)
        _send_udp(radar._bind_port, b"\x00" * 16)
        time.sleep(0.3)
        assert not radar.is_magic_detected()
        radar.stop()

    def test_reset_detection(self, radar):
        radar._listen_only_when_armed = False
        radar.start()
        time.sleep(0.3)
        _send_udp(radar._bind_port, MAGIC_WORD)
        time.sleep(0.3)
        assert radar.is_magic_detected()
        radar.reset_detection()
        assert not radar.is_magic_detected()
        radar.stop()


class TestStopDetection:
    def test_stop_emitted_after_silence(self):
        """Verify _stop_emitted flag is set after silence exceeds timeout."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]

        radar = RadarMonitor(bind_ip="127.0.0.1", bind_port=port, stop_timeout=0.3)
        radar._listen_only_when_armed = False
        radar.start()
        time.sleep(0.5)
        _send_udp(port, MAGIC_WORD, count=3)
        time.sleep(0.5)
        assert radar.is_magic_detected()
        # Wait for recv timeout (1s) + stop_timeout (0.3s)
        time.sleep(2.0)
        with radar._lock:
            assert radar._stop_emitted
        radar.stop()


class TestRateCalculation:
    def test_packet_rate(self, radar):
        radar._listen_only_when_armed = False
        radar.start()
        time.sleep(0.3)
        _send_udp(radar._bind_port, MAGIC_WORD, count=5)
        time.sleep(0.3)
        rate = radar.get_rate()
        assert rate >= 1.0
        radar.stop()


class TestIpFilter:
    def test_allowed_ip_filter(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        r = RadarMonitor(
            bind_ip="127.0.0.1", bind_port=port,
            allowed_ip="192.168.1.100", stop_timeout=0.3,
        )
        r._listen_only_when_armed = False
        r.start()
        time.sleep(0.3)
        # Send from localhost — should be filtered out
        _send_udp(port, MAGIC_WORD)
        time.sleep(0.3)
        assert not r.is_magic_detected()
        r.stop()
