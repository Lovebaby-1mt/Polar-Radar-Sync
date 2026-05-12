"""
Logging configuration for Polar-Radar-Sync.

Configures root logger with console + optional file handler,
matching the logging section of config YAML.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path


def setup_logging(cfg: dict) -> None:
    """
    Configure root logger from config dict.

    Expected config structure::

        logging:
          level: "INFO"
          file_log: true
          console_log: true
          log_dir: "./logs"
    """
    log_cfg = cfg.get("logging", {})
    level_name = log_cfg.get("level", "INFO")
    level = getattr(logging, level_name.upper(), logging.INFO)

    root = logging.getLogger("polar_sync")
    root.setLevel(level)
    root.handlers.clear()

    fmt = logging.Formatter(
        "[%(asctime)s] %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    if log_cfg.get("console_log", True):
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        root.addHandler(sh)

    if log_cfg.get("file_log", False):
        log_dir = Path(log_cfg.get("log_dir", "./logs"))
        log_dir.mkdir(parents=True, exist_ok=True)
        from datetime import datetime
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        fh = logging.FileHandler(log_dir / f"session_{ts}.log", encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)


def get(name: str) -> logging.Logger:
    """Get a logger under the polar_sync namespace."""
    return logging.getLogger(f"polar_sync.{name}")
