"""Tests for TXTWriter — uses tmp_path for file output."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from polar_sync.storage.txt_writer import TXTWriter


@pytest.fixture
def txt_dir(tmp_path):
    return tmp_path / "txt_session"


class TestTXTWriterLifecycle:
    def test_creates_files_on_start(self, txt_dir):
        w = TXTWriter(path_prefix=txt_dir, devices=["Dev1"], sample_rate=130)
        w.start()
        w.stop()
        files = list(txt_dir.iterdir())
        assert len(files) == 2  # ECG + HR

    def test_multi_device_files(self, txt_dir):
        w = TXTWriter(path_prefix=txt_dir, devices=["Dev1", "Dev2"], sample_rate=130)
        w.start()
        w.stop()
        files = list(txt_dir.iterdir())
        assert len(files) == 4  # 2 devices x 2 files

    def test_generate_filename(self):
        p = TXTWriter.generate_filename("./output")
        assert p.name.startswith("session_")
        assert p.parent == Path("./output")


class TestTXTWriterData:
    def test_write_ecg(self, txt_dir):
        w = TXTWriter(path_prefix=txt_dir, devices=["Dev1"], sample_rate=130)
        w.start()
        w.queue_ecg("Dev1", time.perf_counter(), [100.0, 200.0, 300.0])
        w.trigger_flush()
        time.sleep(0.3)
        w.stop()
        # Read ECG file
        ecg_files = [f for f in txt_dir.iterdir() if "ECG" in f.name]
        assert len(ecg_files) == 1
        lines = ecg_files[0].read_text(encoding="utf-8").strip().split("\n")
        # Header + data lines
        data_lines = [ln for ln in lines if not ln.startswith("#")]
        assert len(data_lines) >= 1

    def test_write_hr(self, txt_dir):
        w = TXTWriter(path_prefix=txt_dir, devices=["Dev1"], sample_rate=130)
        w.start()
        w.queue_hr("Dev1", time.perf_counter(), 72.0, [800.0, 810.0])
        w.trigger_flush()
        time.sleep(0.3)
        w.stop()
        hr_files = [f for f in txt_dir.iterdir() if "HR" in f.name]
        assert len(hr_files) == 1
        lines = hr_files[0].read_text(encoding="utf-8").strip().split("\n")
        data_lines = [ln for ln in lines if not ln.startswith("#")]
        assert len(data_lines) >= 1

    def test_event_logging(self, txt_dir):
        w = TXTWriter(path_prefix=txt_dir, devices=["Dev1"], sample_rate=130)
        w.start()
        w.queue_event("TEST_EVENT")
        w.trigger_flush()
        time.sleep(0.3)
        w.stop()
        # Events are written to footer in stop()


class TestTXTWriterFormat:
    def test_ecg_header(self, txt_dir):
        w = TXTWriter(path_prefix=txt_dir, devices=["Dev1"], sample_rate=130)
        w.start()
        w.stop()
        ecg_files = [f for f in txt_dir.iterdir() if "ECG" in f.name]
        content = ecg_files[0].read_text(encoding="utf-8")
        assert "Sample Rate: 130 Hz" in content
        assert "Resolution: 14 bit" in content
        assert "MS, ECG" in content

    def test_hr_header(self, txt_dir):
        w = TXTWriter(path_prefix=txt_dir, devices=["Dev1"], sample_rate=130)
        w.start()
        w.stop()
        hr_files = [f for f in txt_dir.iterdir() if "HR" in f.name]
        content = hr_files[0].read_text(encoding="utf-8")
        assert "Heart Rate data" in content
        assert "HR, RR, MS, SC" in content
