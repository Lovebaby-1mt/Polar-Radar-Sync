"""
Radar UDP monitor (global singleton).

Lightweight UDP listener on port 4098 that:
  - Detects Magic Word in packet header → emits trigger signal
  - Detects silence (no packets for N seconds) → emits stop signal
  - Never saves radar data — this is a shadow monitor only.
"""

from __future__ import annotations

import logging
import socket
import threading
import time
from collections import deque
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

from PyQt6.QtCore import QObject, pyqtSignal

_logger = logging.getLogger("polar_sync.devices.radar")


class RadarMonitor(QObject):
    """
    Radar UDP monitor with Qt signals for trigger/stop detection.

    Signals
    -------
    trigger_detected : emitted when Magic Word is first seen after arm/reset
    stop_detected : emitted when silence exceeds stop_timeout after packets were seen
    packet_rate_updated : emitted with current packets/sec
    """

    trigger_detected = pyqtSignal()
    stop_detected = pyqtSignal()
    packet_rate_updated = pyqtSignal(float)

    def __init__(
        self,
        bind_ip: str = "0.0.0.0",
        bind_port: int = 4098,
        magic_word_hex: str = "0201040306050807",
        stop_timeout: float = 2.0,
        listen_only_when_armed: bool = True,
        allowed_ip: str = "",
    ):
        super().__init__()
        self._bind_ip = bind_ip
        self._bind_port = bind_port
        self._magic_word = bytes.fromhex(magic_word_hex)
        self._stop_timeout = stop_timeout
        self._listen_only_when_armed = listen_only_when_armed
        self._allowed_ip = allowed_ip

        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._running = False
        self.listening = False

        # Detection state
        self.magic_detected = False
        self._last_packet_time = 0.0
        self._total_packets = 0
        self._pkt_window: deque[float] = deque(maxlen=200)
        self._stop_emitted = False

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self, log_fn: Callable[[str], None] | None = None) -> None:
        """Start the monitor thread. Binds immediately unless listen_only_when_armed."""
        self._running = True
        if not self._listen_only_when_armed:
            self._bind()
        self._thread = threading.Thread(target=self._recv_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._close_sock()
        if self._thread:
            self._thread.join(timeout=3)

    # ------------------------------------------------------------------
    # Arm / Disarm
    # ------------------------------------------------------------------

    def arm(self) -> None:
        """Bind UDP socket (if listen_only_when_armed) and reset detection."""
        self.reset_detection()
        if self._listen_only_when_armed and self._running:
            self._bind()

    def disarm(self) -> None:
        """Close UDP socket (if listen_only_when_armed)."""
        if self._listen_only_when_armed:
            self._close_sock()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _bind(self) -> None:
        if self.listening:
            return
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._sock.bind((self._bind_ip, self._bind_port))
            self._sock.settimeout(1.0)
            self.listening = True
            _logger.info("UDP %d bound", self._bind_port)
        except OSError as e:
            _logger.error("Bind fail: %s", e)
            self.listening = False

    def _close_sock(self) -> None:
        if self._sock:
            try:
                self._sock.close()
            except Exception as e:
                _logger.debug("Socket close error: %s", e)
            self._sock = None
        self.listening = False
        self._last_packet_time = 0.0

    def _recv_loop(self) -> None:
        while self._running:
            sock = self._sock
            if sock is None:
                time.sleep(0.1)
                continue
            try:
                data, addr = sock.recvfrom(1024)
                # Source IP filtering
                if self._allowed_ip and addr[0] != self._allowed_ip:
                    continue
                now = time.perf_counter()

                with self._lock:
                    self._last_packet_time = now
                    self._total_packets += 1
                    self._pkt_window.append(now)

                    # Magic word detection
                    if (
                        not self.magic_detected
                        and len(data) >= 8
                        and data[:8] == self._magic_word
                    ):
                        self.magic_detected = True
                        self._stop_emitted = False
                        self.trigger_detected.emit()

                # Check stop condition in main loop
                self._check_stop(now)

            except TimeoutError:
                # Periodically check stop condition
                with self._lock:
                    last = self._last_packet_time
                    seen = self.magic_detected
                if seen and last > 0:
                    self._check_stop(time.perf_counter())
                continue
            except OSError:
                break
            except Exception as e:
                _logger.debug("Recv error: %s", e)
                continue

    def _check_stop(self, now: float) -> None:
        """Emit stop signal if silence exceeds timeout after trigger."""
        with self._lock:
            if (
                self.magic_detected
                and not self._stop_emitted
                and self._last_packet_time > 0
                and (now - self._last_packet_time) > self._stop_timeout
            ):
                self._stop_emitted = True
                self.stop_detected.emit()

    # ------------------------------------------------------------------
    # Status / Reset
    # ------------------------------------------------------------------

    def get_rate(self) -> float:
        """Packets per second over last 1 second."""
        with self._lock:
            now = time.perf_counter()
            while self._pkt_window and now - self._pkt_window[0] > 1.0:
                self._pkt_window.popleft()
            return float(len(self._pkt_window))

    def is_listening(self) -> bool:
        """Thread-safe read of listening state."""
        return self.listening

    def is_magic_detected(self) -> bool:
        """Thread-safe read of magic detection state."""
        with self._lock:
            return self.magic_detected

    def reset_detection(self) -> None:
        """Reset trigger/stop detection state (e.g. on re-arm)."""
        with self._lock:
            self.magic_detected = False
            self._stop_emitted = False
            self._total_packets = 0
            self._last_packet_time = 0.0
            self._pkt_window.clear()
