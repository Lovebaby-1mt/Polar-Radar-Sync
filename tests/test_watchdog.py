"""Tests for ConnectionWatchdog."""

from __future__ import annotations

from polar_sync.sync.watchdog import ConnectionWatchdog, HealthLevel


class TestConnectionWatchdog:
    def test_good_health(self):
        wd = ConnectionWatchdog()
        results = []
        wd.device_health_changed.connect(lambda h: results.append(h))
        h = wd.check("AA:BB", "Dev1", streaming=True, effective_rate=130.0)
        assert h.level == HealthLevel.GOOD
        assert len(results) == 1  # first report always emits

    def test_degraded_health(self):
        wd = ConnectionWatchdog(degraded_rate_min=100.0)
        results = []
        wd.device_health_changed.connect(lambda h: results.append(h))
        # First check at good rate
        wd.check("AA:BB", "Dev1", streaming=True, effective_rate=130.0)
        results.clear()
        # Now degraded
        h = wd.check("AA:BB", "Dev1", streaming=True, effective_rate=50.0)
        assert h.level == HealthLevel.DEGRADED
        assert len(results) == 1

    def test_stale_health(self):
        wd = ConnectionWatchdog()
        results = []
        wd.device_health_changed.connect(lambda h: results.append(h))
        wd.check("AA:BB", "Dev1", streaming=True, effective_rate=130.0)
        results.clear()
        # Near-zero rate = stale
        h = wd.check("AA:BB", "Dev1", streaming=True, effective_rate=0.5)
        assert h.level == HealthLevel.STALE

    def test_not_streaming(self):
        wd = ConnectionWatchdog()
        h = wd.check("AA:BB", "Dev1", streaming=False, effective_rate=0.0)
        assert h.level == HealthLevel.STALE

    def test_no_signal_on_same_status(self):
        wd = ConnectionWatchdog()
        results = []
        wd.device_health_changed.connect(lambda h: results.append(h))
        wd.check("AA:BB", "Dev1", streaming=True, effective_rate=130.0)
        results.clear()
        # Same status — no signal
        wd.check("AA:BB", "Dev1", streaming=True, effective_rate=125.0)
        assert len(results) == 0

    def test_reset_clears_state(self):
        wd = ConnectionWatchdog()
        wd.check("AA:BB", "Dev1", streaming=True, effective_rate=130.0)
        wd.reset()
        assert len(wd._last_status) == 0
