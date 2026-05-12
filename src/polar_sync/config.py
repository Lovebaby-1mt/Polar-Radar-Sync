"""
Configuration loader for Polar-Radar-Sync.
Deep-merges default.yaml with optional user.yaml override.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

_logger = logging.getLogger("polar_sync.config")

_DEFAULT_PATH = Path(__file__).resolve().parents[2] / "config" / "default.yaml"
_USER_PATH = Path(__file__).resolve().parents[2] / "config" / "user.yaml"


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge *override* into *base* (in-place), return base."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    """
    Load configuration with priority: config_path > user.yaml > default.yaml.

    Parameters
    ----------
    config_path : str | Path | None
        Explicit path to a YAML file.  If *None*, auto-detects ``user.yaml``
        in the ``config/`` directory.

    Returns
    -------
    dict
        Fully merged configuration dictionary.
    """
    # 1. Load defaults
    with open(_DEFAULT_PATH, encoding="utf-8") as fh:
        cfg: dict[str, Any] = yaml.safe_load(fh)

    # 2. Determine override source
    override_path = Path(config_path) if config_path else _USER_PATH

    # 3. Merge if exists
    if override_path.exists():
        with open(override_path, encoding="utf-8") as fh:
            user_cfg = yaml.safe_load(fh)
        if user_cfg:
            _deep_merge(cfg, user_cfg)
            _logger.info("Merged %s", override_path.name)
    else:
        _logger.info("No override file, using defaults")

    return cfg


# ---------------------------------------------------------------------------
# Convenience accessors
# ---------------------------------------------------------------------------

def get_device_list(cfg: dict) -> list[dict]:
    """Return list of Polar device dicts (name + mac)."""
    return cfg.get("polar", {}).get("devices", [])


def get_magic_word_bytes(cfg: dict) -> bytes:
    """Return magic word as raw bytes."""
    return bytes.fromhex(cfg["radar"]["magic_word"])


def ensure_dirs(cfg: dict) -> None:
    """Create output and log directories if they don't exist."""
    from pathlib import Path
    Path(cfg["storage"]["output_dir"]).mkdir(parents=True, exist_ok=True)
    Path(cfg["storage"]["log_dir"]).mkdir(parents=True, exist_ok=True)


def sanitize_device_name(name: str) -> str:
    """Sanitize a BLE device name for use in file paths and HDF5 group names."""
    import re
    return re.sub(r'[^a-zA-Z0-9_\-]', '_', name)


def validate_mac(mac: str) -> bool:
    """Validate MAC address format (XX:XX:XX:XX:XX:XX)."""
    import re
    return bool(re.match(r'^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$', mac))


def save_user_config(key: str, value: Any) -> None:
    """
    Persist a single config override to config/user.yaml.

    Parameters
    ----------
    key : str
        Dot-separated config path, e.g. "storage.output_dir".
    value : Any
        Value to store (must be YAML-serializable).
    """
    # Load existing user config
    user_cfg: dict[str, Any] = {}
    if _USER_PATH.exists():
        with open(_USER_PATH, encoding="utf-8") as fh:
            user_cfg = yaml.safe_load(fh) or {}

    # Walk the dot path and set the value
    parts = key.split(".")
    target = user_cfg
    for part in parts[:-1]:
        target = target.setdefault(part, {})
    target[parts[-1]] = value

    # Write back
    _USER_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(_USER_PATH, "w", encoding="utf-8") as fh:
        yaml.dump(user_cfg, fh, default_flow_style=False)
    _logger.info("Saved %s = %s to %s", key, value, _USER_PATH.name)
