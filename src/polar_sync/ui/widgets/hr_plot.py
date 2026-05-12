"""HR (heart rate) plot widget using pyqtgraph."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg


class HRPlotWidget(pg.PlotWidget):
    """
    Real-time heart rate display.

    Shows rolling HR (BPM) over time for one device with numeric readout.
    """

    def __init__(self, device_name: str, parent=None):
        super().__init__(parent)
        self._device_name = device_name
        self._last_bpm: float = 0.0

        self.setBackground("#1E1E2E")
        self.showGrid(x=False, y=True, alpha=0.15)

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
        self._curve.setDownsampling(auto=True)
        self._curve.setClipToView(True)
        self._update_title()

    def _update_title(self) -> None:
        bpm_str = f"{self._last_bpm:.0f}" if self._last_bpm > 0 else "--"
        self.setTitle(
            f"<b>{self._device_name}</b> HR  "
            f"<span style='color:#F38BA8; font-size:14pt;'>{bpm_str}</span>"
            f"<span style='color:#A6ADC8; font-size:10pt;'> bpm</span>",
            color="#CDD6F4", size="11pt",
        )

    def update_data(self, timestamps: np.ndarray, values: np.ndarray) -> None:
        if len(values) == 0:
            return

        t_now = timestamps[-1]
        t_rel = timestamps - t_now

        start_idx = int(np.searchsorted(t_rel, -60.0))
        t_vis = t_rel[start_idx:]
        v_vis = values[start_idx:]

        if len(v_vis) == 0:
            return

        self.setXRange(max(t_vis[0], -60), 0)

        if len(v_vis) > 2:
            vmin, vmax = float(np.min(v_vis)), float(np.max(v_vis))
            margin = max((vmax - vmin) * 0.2, 10)
            self.setYRange(max(vmin - margin, 30), min(vmax + margin, 220))

        self._curve.setData(t_vis, v_vis)

        new_bpm = float(v_vis[-1])
        if abs(new_bpm - self._last_bpm) > 0.5:
            self._last_bpm = new_bpm
            self._update_title()
