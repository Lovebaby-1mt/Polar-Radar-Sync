"""ECG real-time plot widget using pyqtgraph."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg


class ECGPlotWidget(pg.PlotWidget):
    """
    Real-time ECG waveform display.

    Shows rolling ECG data for one device channel.
    """

    def __init__(self, device_name: str, window_seconds: float = 10.0, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        self._window_seconds = window_seconds

        self.setBackground("#1E1E2E")
        self.showGrid(x=False, y=True, alpha=0.15)

        # Hide bottom axis (we use relative time in the view)
        ax = self.getAxis("bottom")
        ax.setStyle(showValues=False)
        ax.setLabel("")  # remove the "A" label

        self.setLabel("left", "ECG", units="a.u.")
        self.setYRange(-3000, 3000)
        self.setXRange(-self._window_seconds, 0)

        self._curve = self.plot(pen=pg.mkPen(color="#A6E3A1", width=1.5))
        self._curve.setDownsampling(auto=True)
        self._curve.setClipToView(True)
        self._quality_color = "#A6E3A1"
        self._update_title()

    def _update_title(self) -> None:
        self.setTitle(
            f"<span style='color:{self._quality_color}; font-size:16pt;'>●</span> "
            f"<b>{self._device_name}</b>",
            color="#CDD6F4", size="11pt",
        )

    def update_quality(self, level: str) -> None:
        """Update the quality indicator dot color in the title."""
        colors = {"good": "#A6E3A1", "warning": "#F9E2AF", "error": "#F38BA8"}
        self._quality_color = colors.get(level, "#A6E3A1")
        self._update_title()

    def update_data(self, timestamps: np.ndarray, values: np.ndarray) -> None:
        """Update the displayed waveform."""
        if len(values) == 0:
            return

        # Convert absolute timestamps to relative (seconds ago)
        t_now = timestamps[-1]
        t_rel = timestamps - t_now  # negative values = past

        # Use searchsorted for monotonic timestamp slicing (faster than boolean mask)
        cutoff = -self._window_seconds
        start_idx = int(np.searchsorted(t_rel, cutoff))
        t_vis = t_rel[start_idx:]
        v_vis = values[start_idx:]

        if len(v_vis) == 0:
            return

        # Auto Y range
        if len(v_vis) > 10:
            vmin, vmax = float(np.min(v_vis)), float(np.max(v_vis))
            margin = max((vmax - vmin) * 0.15, 200)
            self.setYRange(vmin - margin, vmax + margin)

        self._curve.setData(t_vis, v_vis)
