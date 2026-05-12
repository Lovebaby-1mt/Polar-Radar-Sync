"""
Unified reset operations.

Two types:
  - **Soft reset** (signal only): clears display buffers, recalculates baseline,
    resets counters.  Device stays connected, state unchanged.
  - **Hard reset** (device): disconnects BLE, clears ALL buffers, returns to SCANNING.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from polar_sync.signal.buffer import SignalBuffer
    from polar_sync.state import StateMachine


def soft_reset(buffers: dict[str, "SignalBuffer"]) -> dict[str, float]:
    """
    Perform a soft (signal-only) reset.

    Clears display buffers, applies baseline correction, resets counters.
    Recording buffers are NOT touched.

    Parameters
    ----------
    buffers : dict[str, SignalBuffer]
        Map of device_name → SignalBuffer.

    Returns
    -------
    dict[str, float]
        Per-device baseline offsets that were subtracted.
    """
    baselines: dict[str, float] = {}
    for name, buf in buffers.items():
        baseline = buf.correct_baseline()
        buf.reset_display()
        baselines[name] = baseline
    return baselines


def hard_reset(
    buffers: dict[str, "SignalBuffer"],
    state_machine: "StateMachine",
) -> None:
    """
    Perform a hard (device) reset.

    Clears ALL buffers, forces state to SCANNING.
    Caller is responsible for stopping streams and disconnecting BLE
    before invoking this.

    Parameters
    ----------
    buffers : dict[str, SignalBuffer]
        Map of device_name → SignalBuffer.
    state_machine : StateMachine
        Global state machine instance.
    """
    for buf in buffers.values():
        buf.reset_all()
    state_machine.hard_reset()
