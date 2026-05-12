"""Tests for config loader."""
import pytest
import yaml
import tempfile
from pathlib import Path
from polar_sync.config import load_config, _deep_merge, get_device_list, get_magic_word_bytes


class TestConfig:
    def test_load_defaults(self):
        cfg = load_config()
        assert "polar" in cfg
        assert "radar" in cfg
        assert "storage" in cfg

    def test_device_list(self):
        cfg = load_config()
        devices = get_device_list(cfg)
        assert len(devices) >= 1
        assert devices[0]["mac"] == "24:AC:AC:0B:D6:5E"

    def test_magic_word(self):
        cfg = load_config()
        mw = get_magic_word_bytes(cfg)
        assert mw == bytes.fromhex("0201040306050807")
        assert len(mw) == 8

    def test_deep_merge(self):
        base = {"a": 1, "b": {"c": 2, "d": 3}}
        override = {"b": {"c": 99}, "e": 5}
        result = _deep_merge(base, override)
        assert result["a"] == 1
        assert result["b"]["c"] == 99
        assert result["b"]["d"] == 3
        assert result["e"] == 5

    def test_custom_config_override(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
            yaml.dump({"polar": {"ecg_sample_rate": 250}}, f)
            f.flush()
            cfg = load_config(f.name)
            assert cfg["polar"]["ecg_sample_rate"] == 250
            # Other defaults still present
            assert cfg["radar"]["bind_port"] == 4098
        Path(f.name).unlink()
