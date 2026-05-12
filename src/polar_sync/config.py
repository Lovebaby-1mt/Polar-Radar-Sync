"""
Configuration loader for Polar-Radar-Sync.
Deep-merges default.yaml with optional user.yaml override.
"""

from __future__ import annotations

import yaml
from pathlib import Path
from typing import Any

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
    with open(_DEFAULT_PATH, "r", encoding="utf-8") as fh:
        cfg: dict[str, Any] = yaml.safe_load(fh)

    # 2. Determine override source
    override_path = Path(config_path) if config_path else _USER_PATH

    # 3. Merge if exists
    if override_path.exists():
        with open(override_path, "r", encoding="utf-8") as fh:
            user_cfg = yaml.safe_load(fh)
        if user_cfg:
            _deep_merge(cfg, user_cfg)
            print(f"[CONFIG] Merged {override_path.name}")
    else:
        print(f"[CONFIG] No override file, using defaults")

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
