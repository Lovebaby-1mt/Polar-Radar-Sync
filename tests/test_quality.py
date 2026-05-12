"""Tests for QualityMonitor."""
import pytest
from polar_sync.signal.quality import QualityMonitor, QualityLevel


class TestQualityMonitor:
    def test_good_signal(self):
        qm = QualityMonitor()
        report = qm.check(samples=list(range(50)), current_rate=130)
        assert report.level == QualityLevel.GOOD

    def test_flat_signal_electrode_off(self):
        qm = QualityMonitor()
        report = qm.check(samples=[100.0] * 50, current_rate=130)
        assert not report.electrode_ok
        assert report.level == QualityLevel.ERROR

    def test_low_rate_warning(self):
        qm = QualityMonitor(min_rate=100)
        report = qm.check(samples=list(range(50)), current_rate=50)
        assert not report.rate_ok
        assert report.level == QualityLevel.WARNING

    def test_no_samples(self):
        qm = QualityMonitor()
        report = qm.check(samples=None, current_rate=130)
        assert report.level == QualityLevel.GOOD
