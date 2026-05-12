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

        self._curve = self.plot(pen=pg.mkPen(color="#A6E3A1", width=1.5))
        self.setTitle(f"<b>{device_name}</b>", color="#CDD6F4", size="11pt")

    def update_data(self, timestamps: np.ndarray, values: np.ndarray) -> None:
        """Update the displayed waveform."""
        if len(values) == 0:
            return

        # Convert absolute timestamps to relative (seconds ago)
        t_now = timestamps[-1]
        t_rel = timestamps - t_now  # negative values = past

        # Show only the visible window
        mask = t_rel >= -self._window_seconds
        t_vis = t_rel[mask]
        v_vis = values[mask]

        if len(v_vis) == 0:
            return

        self.setXRange(-self._window_seconds, 0)

        # Auto Y range
        if len(v_vis) > 10:
            vmin, vmax = float(np.min(v_vis)), float(np.max(v_vis))
            margin = max((vmax - vmin) * 0.15, 200)
            self.setYRange(vmin - margin, vmax + margin)

        self._curve.setData(t_vis, v_vis)
