"""Shared test fixtures."""

from __future__ import annotations

import pytest

from polar_sync.devices.polar import DeviceManager
from polar_sync.devices.radar import RadarMonitor
from polar_sync.state import StateMachine


@pytest.fixture
def cfg() -> dict:
    """Default config for testing."""
    return {
        "polar": {
            "ecg_sample_rate": 130,
            "ecg_resolution": 14,
            "stable_rate_min": 100,
            "devices": [],
        },
        "storage": {"output_dir": "./output"},
        "display": {"ecg_window_seconds": 10},
    }


@pytest.fixture
def state_machine() -> StateMachine:
    """Fresh state machine starting at SCANNING."""
    return StateMachine()


@pytest.fixture
def device_manager(cfg) -> DeviceManager:
    """DeviceManager with config."""
    return DeviceManager(cfg)


@pytest.fixture
def radar_monitor() -> RadarMonitor:
    """RadarMonitor bound to localhost high port for testing."""
    return RadarMonitor(bind_port=0, stop_timeout=0.5)
