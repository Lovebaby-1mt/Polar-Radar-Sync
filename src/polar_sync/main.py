"""
Polar-Radar-Sync v2.0 entry point.
"""

from __future__ import annotations

import sys


def main() -> int:
    from PyQt6.QtWidgets import QApplication

    from polar_sync.config import ensure_dirs, load_config
    from polar_sync.devices.polar import DeviceManager
    from polar_sync.devices.radar import RadarMonitor
    from polar_sync.log import setup_logging
    from polar_sync.state import StateMachine
    from polar_sync.sync.controller import RecordingController
    from polar_sync.ui.main_window import MainWindow
    from polar_sync.ui.themes.dark import apply_dark_theme

    # Load config
    cfg = load_config()
    ensure_dirs(cfg)
    setup_logging(cfg)

    # Create QApplication
    app = QApplication(sys.argv)
    app.setApplicationName("Polar-Radar-Sync")
    app.setApplicationVersion("2.0.0")
    apply_dark_theme(app)

    # Core components
    state_machine = StateMachine()
    device_manager = DeviceManager(cfg)  # empty initially, devices added on scan/connect
    radar_monitor = RadarMonitor(
        bind_ip=cfg["radar"]["bind_ip"],
        bind_port=cfg["radar"]["bind_port"],
        magic_word_hex=cfg["radar"]["magic_word"],
        stop_timeout=cfg["radar"]["stop_timeout"],
        listen_only_when_armed=cfg["radar"]["listen_only_when_armed"],
        allowed_ip=cfg["radar"].get("dca1000_ip", ""),
    )

    # Start radar monitor
    radar_monitor.start()

    # Recording controller
    controller = RecordingController(
        state_machine=state_machine,
        device_manager=device_manager,
        radar_monitor=radar_monitor,
        pre_trigger_ms=cfg.get("sync", {}).get("pre_trigger_ms", 500.0),
        cfg=cfg,
    )
    controller.output_dir = cfg["storage"]["output_dir"]

    # Main window
    window = MainWindow(
        cfg=cfg,
        state_machine=state_machine,
        device_manager=device_manager,
        radar_monitor=radar_monitor,
        controller=controller,
    )
    window.show()

    ret = app.exec()

    # Cleanup
    radar_monitor.stop()
    device_manager.stop_all()

    return ret


if __name__ == "__main__":
    sys.exit(main())
