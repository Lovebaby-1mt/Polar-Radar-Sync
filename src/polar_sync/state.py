"""
Finite state machine for Polar-Radar-Sync.

State Diagram::

    SCANNING ──connect──▶ WARMUP ──stable──▶ READY
        ▲                                       │  │
        │                            arm        │  │  disarm
        │                              ▼        │  │
        │                           ARMED ◀─────┘  │
        │                              │            │
        │                         trigger           │
        │                              ▼            │
        └──── hard_reset        RECORDING ──stop───▶┘

Global transitions (from any state):
    - hard_reset → SCANNING
    - connection_lost → SCANNING

Soft reset (signal only, no state change):
    - Allowed in: READY, ARMED, WARMUP
    - Clears buffers and statistics, device stays connected
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, ClassVar

if TYPE_CHECKING:
    from collections.abc import Callable

# ---------------------------------------------------------------------------
# State & Mode enums
# ---------------------------------------------------------------------------

class DeviceState(StrEnum):
    SCANNING = "scanning"
    WARMUP = "warmup"
    READY = "ready"
    ARMED = "armed"
    RECORDING = "recording"


class RecordingMode(StrEnum):
    MANUAL = "manual"   # Mode A: manual REC/STOP
    SYNC = "sync"       # Mode B: ARM → radar trigger → auto record


# ---------------------------------------------------------------------------
# Valid transitions
# ---------------------------------------------------------------------------

_TRANSITIONS: dict[tuple[DeviceState, DeviceState], str] = {
    # Normal flow
    (DeviceState.SCANNING, DeviceState.WARMUP): "connected",
    (DeviceState.WARMUP, DeviceState.READY): "stable",
    (DeviceState.READY, DeviceState.ARMED): "arm",
    (DeviceState.ARMED, DeviceState.RECORDING): "trigger",
    # Returns
    (DeviceState.ARMED, DeviceState.READY): "disarm",
    (DeviceState.RECORDING, DeviceState.READY): "stop",
    # Manual recording (Mode A)
    (DeviceState.READY, DeviceState.RECORDING): "manual_rec",
    # Connection lost
    (DeviceState.WARMUP, DeviceState.SCANNING): "lost",
    (DeviceState.READY, DeviceState.SCANNING): "lost",
    (DeviceState.ARMED, DeviceState.SCANNING): "lost",
    (DeviceState.RECORDING, DeviceState.SCANNING): "lost",
}

# Hard reset: any state → SCANNING
_HARD_RESET_STATES = set(DeviceState) - {DeviceState.SCANNING}

# Soft reset allowed states
_SOFT_RESET_STATES = {DeviceState.READY, DeviceState.ARMED, DeviceState.WARMUP}


# ---------------------------------------------------------------------------
# StateMachine
# ---------------------------------------------------------------------------

@dataclass
class TransitionEvent:
    """Emitted when a state transition occurs."""
    from_state: DeviceState
    to_state: DeviceState
    action: str


class StateMachine:
    """
    Thread-safe finite state machine with transition guards.

    Usage::

        sm = StateMachine()
        sm.on_transition.append(my_callback)
        sm.transition(DeviceState.WARMUP)  # SCANNING → WARMUP
    """

    def __init__(self, initial: DeviceState = DeviceState.SCANNING):
        self._lock = threading.Lock()
        self._state = initial
        self.on_transition: list[Callable[[TransitionEvent], None]] = []

    @property
    def state(self) -> DeviceState:
        with self._lock:
            return self._state

    def can_transition(self, target: DeviceState) -> bool:
        with self._lock:
            if target == DeviceState.SCANNING and self._state != DeviceState.SCANNING:
                return True
            return (self._state, target) in _TRANSITIONS

    def transition(self, target: DeviceState, reason: str = "") -> bool:
        """
        Attempt state transition.  Returns True on success.

        Parameters
        ----------
        target : DeviceState
            Desired next state.
        reason : str
            Optional human-readable reason for logging.
        """
        with self._lock:
            # Hard reset shortcut
            if target == DeviceState.SCANNING and self._state != DeviceState.SCANNING:
                action = reason or "hard_reset"
                old = self._state
                self._state = target
                self._emit(old, target, action)
                return True

            key = (self._state, target)
            if key not in _TRANSITIONS:
                return False

            action = _TRANSITIONS[key]
            old = self._state
            self._state = target
            self._emit(old, target, action)
            return True

    def hard_reset(self) -> None:
        """Force transition to SCANNING from any state."""
        self.transition(DeviceState.SCANNING, reason="hard_reset")

    def can_soft_reset(self) -> bool:
        """Check if soft reset (signal only) is allowed in current state."""
        return self._state in _SOFT_RESET_STATES

    def _emit(self, from_s: DeviceState, to_s: DeviceState, action: str) -> None:
        event = TransitionEvent(from_s, to_s, action)
        for cb in self.on_transition:
            try:
                cb(event)
            except Exception:
                logging.getLogger("polar_sync.state").debug("Observer error", exc_info=True)

    # ------------------------------------------------------------------
    # State colour mapping (for UI)
    # ------------------------------------------------------------------

    STATE_COLORS: ClassVar[dict[DeviceState, str]] = {
        DeviceState.SCANNING: "#6C7086",   # grey
        DeviceState.WARMUP: "#CBA6F7",     # purple
        DeviceState.READY: "#89B4FA",      # blue
        DeviceState.ARMED: "#F9E2AF",      # yellow
        DeviceState.RECORDING: "#A6E3A1",  # green
    }

    def color(self) -> str:
        return self.STATE_COLORS.get(self._state, "#6C7086")
