"""
Signal quality monitoring.

Detects:
  - Electrode detachment (flat-line at min/max ADC)
  - Signal saturation
  - Sampling rate anomalies
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class QualityLevel(StrEnum):
    GOOD = "good"
    WARNING = "warning"
    ERROR = "error"


@dataclass
class QualityReport:
    level: QualityLevel
    electrode_ok: bool
    rate_ok: bool
    saturation_ok: bool
    message: str


class QualityMonitor:
    """
    Per-device signal quality checker.

    Parameters
    ----------
    adc_resolution : int
        ECG ADC resolution in bits (default 14).
    min_rate : float
        Minimum acceptable ECG sample rate.
    """

    def __init__(self, adc_resolution: int = 14, min_rate: float = 100.0):
        self._adc_max = (1 << adc_resolution) - 1
        self._adc_min = -(1 << (adc_resolution - 1))
        self._min_rate = min_rate

    def check(
        self,
        samples: list[float] | None = None,
        current_rate: float = 0.0,
    ) -> QualityReport:
        """
        Run all quality checks.

        Parameters
        ----------
        samples : list[float] | None
            Recent ECG samples for electrode/saturation check.
        current_rate : float
            Current effective sample rate.
        """
        electrode_ok = True
        saturation_ok = True
        rate_ok = True
        issues: list[str] = []

        # Electrode check
        if samples and len(samples) >= 10:
            unique = len(set(samples[-50:] if len(samples) >= 50 else samples))
            if unique <= 2:
                electrode_ok = False
                issues.append("Electrode may be detached (flat signal)")

            # Saturation: samples stuck at min/max
            max_count = sum(1 for v in samples[-20:] if v >= self._adc_max * 0.95)
            min_count = sum(1 for v in samples[-20:] if v <= self._adc_min * 0.95)
            if max_count > 15 or min_count > 15:
                saturation_ok = False
                issues.append("Signal saturation detected")

        # Rate check
        if current_rate > 0 and current_rate < self._min_rate:
            rate_ok = False
            issues.append(
                f"Low ECG rate: {current_rate:.0f} Hz < {self._min_rate:.0f} Hz"
            )

        # Determine overall level
        if not electrode_ok or not saturation_ok:
            level = QualityLevel.ERROR
        elif not rate_ok:
            level = QualityLevel.WARNING
        else:
            level = QualityLevel.GOOD

        return QualityReport(
            level=level,
            electrode_ok=electrode_ok,
            rate_ok=rate_ok,
            saturation_ok=saturation_ok,
            message="; ".join(issues) if issues else "OK",
        )
