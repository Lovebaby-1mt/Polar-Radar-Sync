"""HR (heart rate) plot widget using pyqtgraph."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg


class HRPlotWidget(pg.PlotWidget):
    """
    Real-time heart rate display.

    Shows rolling HR (BPM) over time for one device.
    """

    def __init__(self, device_name: str, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        self._window_points = 300  # last 300 HR updates

        self.setBackground("#1E1E2E")
        self.showGrid(x=False, y=True, alpha=0.15)

        # Hide bottom axis label
        ax = self.getAxis("bottom")
        ax.setStyle(showValues=False)
        ax.setLabel("")

        self.setLabel("left", "HR", units="bpm")
        self.setYRange(40, 200)

        self._curve = self.plot(
            pen=pg.mkPen(color="#F38BA8", width=2),
            symbol="o",
            symbolSize=4,
            symbolBrush="#F38BA8",
        )
        self.setTitle(f"{device_name} HR", color="#A6ADC8", size="9pt")

    def update_data(self, timestamps: np.ndarray, values: np.ndarray) -> None:
        if len(values) == 0:
            return

        # Relative time axis
        t_now = timestamps[-1]
        t_rel = timestamps - t_now

        # Show last 60 seconds
        mask = t_rel >= -60.0
        t_vis = t_rel[mask]
        v_vis = values[mask]

        if len(v_vis) == 0:
            return

        self.setXRange(max(t_vis[0], -60), 0)

        # Auto Y with reasonable bounds
        if len(v_vis) > 2:
            vmin, vmax = float(np.min(v_vis)), float(np.max(v_vis))
            margin = max((vmax - vmin) * 0.2, 10)
            self.setYRange(max(vmin - margin, 30), min(vmax + margin, 220))

        self._curve.setData(t_vis, v_vis)
