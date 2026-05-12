"""Tests for HDF5Writer — uses tmp_path for file output."""

from __future__ import annotations

import time

import h5py
import numpy as np
import pytest

from polar_sync.storage.hdf5_writer import HDF5Writer


@pytest.fixture
def h5_path(tmp_path):
    return tmp_path / "test.h5"


class TestHDF5WriterLifecycle:
    def test_creates_file(self, h5_path):
        w = HDF5Writer(path=h5_path, devices=["Dev1"])
        w.start()
        w.stop()
        assert h5_path.exists()

    def test_single_device_structure(self, h5_path):
        w = HDF5Writer(path=h5_path, devices=["Dev1"])
        w.start()
        w.stop()
        with h5py.File(str(h5_path), "r") as f:
            assert "ecg" in f
            assert "hr" in f
            assert "metadata" in f
            assert "event_log" in f
            assert "timestamps" in f["ecg"]
            assert "voltages" in f["ecg"]

    def test_multi_device_structure(self, h5_path):
        w = HDF5Writer(path=h5_path, devices=["Dev1", "Dev2"])
        w.start()
        w.stop()
        with h5py.File(str(h5_path), "r") as f:
            assert "Dev1/ecg" in f
            assert "Dev2/ecg" in f
            assert "Dev1/hr" in f
            assert "Dev2/hr" in f


class TestHDF5WriterData:
    def test_write_ecg_readback(self, h5_path):
        w = HDF5Writer(path=h5_path, devices=["Dev1"])
        w.start()
        ts = time.perf_counter()
        w.queue_ecg("Dev1", ts, [100.0, 200.0, 300.0])
        w.trigger_flush()
        time.sleep(0.5)
        w.stop()
        with h5py.File(str(h5_path), "r") as f:
            ts_arr = f["ecg/timestamps"][:]
            v_arr = f["ecg/voltages"][:]
            assert len(ts_arr) == 3
            assert len(v_arr) == 3
            np.testing.assert_array_almost_equal(v_arr, [100.0, 200.0, 300.0])

    def test_write_hr_readback(self, h5_path):
        w = HDF5Writer(path=h5_path, devices=["Dev1"])
        w.start()
        w.queue_hr("Dev1", time.perf_counter(), 72.0, [800.0])
        w.trigger_flush()
        time.sleep(0.5)
        w.stop()
        with h5py.File(str(h5_path), "r") as f:
            bpm = f["hr/bpm"][:]
            assert len(bpm) == 1
            assert bpm[0] == pytest.approx(72.0)

    def test_event_log(self, h5_path):
        w = HDF5Writer(path=h5_path, devices=["Dev1"])
        w.start()
        w.queue_event("TEST_EVENT")
        w.trigger_flush()
        time.sleep(0.5)
        w.stop()
        with h5py.File(str(h5_path), "r") as f:
            events = f["event_log"][:]
            assert len(events) == 1
            assert events[0] in (b"TEST_EVENT", "TEST_EVENT")


class TestHDF5Metadata:
    def test_metadata_attrs(self, h5_path):
        w = HDF5Writer(path=h5_path, devices=["Dev1"], sample_rate=130)
        w.start()
        w.stop()
        with h5py.File(str(h5_path), "r") as f:
            meta = f["metadata"]
            assert meta.attrs["ecg_sample_rate"] == 130
            assert "session_start" in meta.attrs
            assert "session_end" in meta.attrs
            assert meta.attrs["ecg_total_samples"] == 0

    def test_metadata_with_data(self, h5_path):
        w = HDF5Writer(path=h5_path, devices=["Dev1"])
        w.start()
        w.queue_ecg("Dev1", time.perf_counter(), [1.0, 2.0, 3.0])
        w.queue_hr("Dev1", time.perf_counter(), 72.0, [])
        w.trigger_flush()
        time.sleep(0.5)
        w.stop()
        with h5py.File(str(h5_path), "r") as f:
            meta = f["metadata"]
            assert meta.attrs["ecg_total_samples"] == 3
            assert meta.attrs["hr_total_updates"] == 1

    def test_compression(self, h5_path):
        w = HDF5Writer(path=h5_path, devices=["Dev1"], compression="gzip")
        w.start()
        w.stop()
        with h5py.File(str(h5_path), "r") as f:
            assert f["ecg/timestamps"].compression == "gzip"
