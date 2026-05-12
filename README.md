# Polar-Radar-Sync v2.2

> Multi-device Polar H10 ECG synchronous acquisition platform, triggered by mmWave radar UDP stream.

---

## 1. Overview

Polar-Radar-Sync is a **shadow system** for mmWave Studio. It does NOT control radar recording. Instead, it monitors the radar's UDP raw data stream for Magic Word packets and triggers synchronized ECG recording on multiple Polar H10 devices.

### Core Features

- **Multi-device**: Scan BLE nearby Polar devices, independently connect/disconnect each one
- **Dual mode**: Manual (Mode A) or Radar-synced (Mode B) recording
- **Dual reset**: Soft reset (clear signals, keep connection) vs Hard reset (disconnect all)
- **Dual output**: TXT (GroundTruth_Polar compatible) + HDF5 (compressed, multi-device)
- **WARMUP stability gate**: Waits for stable ECG rate before allowing recording
- **Connection health watchdog**: GOOD / DEGRADED / STALE per-device monitoring
- **Recording progress**: Live elapsed time and sample count during recording
- **Quality visualization**: Colored dot indicator (green/yellow/red) on ECG plots
- **Connection retry**: Failed devices show Retry button
- **Config persistence**: Output directory saved across sessions
- **Dark theme**: Catppuccin Mocha UI

---

## 2. Architecture

```
┌──────────────────────────────────────────────────────────┐
│  UI Layer (PyQt6 + pyqtgraph, 30Hz refresh)              │
│  ├── Control Bar (mode, ARM/REC/STOP, reset, path)       │
│  ├── Device Panel (BLE scan + per-device connect)         │
│  ├── ECG/HR Plots (dynamically added per device)          │
│  ├── Radar Panel (status indicator)                       │
│  └── Log Console                                          │
├──────────────────────────────────────────────────────────┤
│  Sync Layer                                               │
│  ├── RecordingController (ARM/REC/STOP/HARD/SOFT RESET)   │
│  └── ConnectionWatchdog (GOOD/DEGRADED/STALE health)      │
├──────────────────────────────────────────────────────────┤
│  Device Layer                                             │
│  ├── DeviceScanner (bleak BLE scan, background thread)    │
│  ├── PolarCollector × N (BLE + asyncio, per-device thread)│
│  └── RadarMonitor (UDP 4098, singleton)                   │
├──────────────────────────────────────────────────────────┤
│  Signal Layer                                             │
│  ├── SignalBuffer (display ring + recording queue)        │
│  ├── SignalReset (soft/hard)                              │
│  └── QualityMonitor                                       │
├──────────────────────────────────────────────────────────┤
│  Storage Layer                                            │
│  ├── TXTWriter (thread-safe queue + flush to text files)  │
│  └── HDF5Writer (thread-safe queue + compressed datasets) │
└──────────────────────────────────────────────────────────┘
```

---

## 3. State Machine

```
SCANNING ──scan+connect──▶ WARMUP ──stable──▶ READY
    ▲                                       │  │
    │                          arm           │  │  disarm
    │                            ▼           │  │
    │                         ARMED ◀────────┘  │
    │                            │                │
    │                       radar trigger         │
    │                            ▼                │
    └──── hard_reset      RECORDING ──stop───────┘
```

| State | Description |
|-------|-------------|
| SCANNING | Initial state, no device connected |
| WARMUP | BLE connected, waiting for stable ECG stream |
| READY | Streaming stably, ready to record |
| ARMED | (Sync mode only) Waiting for radar Magic Word |
| RECORDING | Actively writing ECG/HR to disk |

---

## 4. Installation

### Prerequisites

- Python 3.12+ (tested on 3.14)
- Polar H10 sensor(s)
- mmWave radar + DCA1000 (for sync mode)

### Install

```bash
cd D:\workspace\Polar-Radar-Sync
pip install -e .
```

### Dependencies

| Package | Purpose |
|---------|---------|
| PyQt6 | GUI framework |
| pyqtgraph | Real-time ECG/HR plotting |
| numpy | Signal processing |
| bleak | BLE device scanning |
| polar_python | Polar H10 BLE communication |
| PyYAML | Configuration files |

---

## 5. Configuration

Edit `config/default.yaml` or override with `config/user.yaml` (git-ignored):

```yaml
polar:
  devices:
    - name: "Device_01_Chest"
      mac: "24:AC:AC:0B:D6:5E"
  ecg_sample_rate: 130
  ecg_resolution: 14
  auto_reconnect: true
  max_reconnect: 5
  reconnect_delay: 3.0

radar:
  bind_ip: "0.0.0.0"
  bind_port: 4098
  magic_word: "0201040306050807"
  stop_timeout: 2.0
  listen_only_when_armed: true

storage:
  output_dir: "D:/workspace/datasets/dataset_real"
  flush_interval: 2.0

display:
  ecg_window_seconds: 10.0
  hr_history_points: 300
  refresh_interval_ms: 33   # 30 Hz

logging:
  level: "INFO"
  log_dir: "D:/workspace/datasets/dataset_real/logs"
```

---

## 6. Usage

### Launch

```bash
cd D:\workspace\Polar-Radar-Sync
python -m polar_sync
```

### Keyboard Shortcuts

| Key | Action |
|-----|--------|
| SPACE | Context action (ARM / REC / STOP) |
| A | Switch to Mode A (Manual) |
| B | Switch to Mode B (Sync) |
| R | Soft reset (clear signals) |
| X | Hard reset (disconnect all) |
| Q / ESC | Quit |

### Mode B (Sync) Workflow

1. Click **Scan for Devices** → discovers nearby Polar H10 via BLE
2. Click **Connect** on each device → independently connects and starts streaming
3. Set output directory via **Browse...**
4. Click **ARM** → system waits for radar trigger
5. mmWave Studio starts recording → Magic Word detected → ECG recording starts
6. mmWave Studio stops → UDP silence → ECG recording stops, files saved

### Mode A (Manual) Workflow

1. Scan and connect devices
2. Click **REC** → recording starts immediately
3. Click **STOP** → recording stops, files saved

### Per-device Management

- Each device has independent **Connect** / **Disconnect** buttons
- Multiple devices can be connected simultaneously
- Disconnecting one device does NOT affect others
- If all devices disconnect during recording, recording stops automatically

---

## 7. Output Format

### File Structure

Each recording session creates a directory:

```
output_dir/
└── session_20260512_172234/
    ├── ECG_2026.5.12_17.22.34.txt
    └── HR_2026.5.12_17.22.34.txt
```

Multi-device adds device name prefix:

```
session_20260512_172234/
    ├── Device_01_Chest_ECG_2026.5.12_17.22.34.txt
    ├── Device_01_Chest_HR_2026.5.12_17.22.34.txt
    ├── Device_02_ECG_2026.5.12_17.22.34.txt
    └── Device_02_HR_2026.5.12_17.22.34.txt
```

### HR File Format

Compatible with GroundTruth_Polar reference (Polar SDK export format):

```
# File: Heart Rate data
# Collection Timestamp: 2026.5.12 17.22.34
# Device Info: Device_01_Chest
# Application Version: 2.0.0
# Columns:
# 1. Heart Rate (beats per minute) (HR)
# 2. RR interval (time between two beats) in milliseconds (RR)
# 3. Measurement sample timestamps in milliseconds (MS)
# 4. Skin Contact Status (0 = false, 1 = true) (SC)
HR, RR, MS, SC
0, 566, 566, 0
105, 563, 1129, 1
105, 565, 1694, 1
```

### ECG File Format

```
# File: ECG data
# Collection Timestamp: 2026.5.12 17.22.34
# Sample Rate: 130 Hz
# Resolution: 14 bit
# Device: Device_01_Chest
# Columns:
# 1. Timestamp in milliseconds (MS)
# 2. ECG Voltage raw ADC (ECG)
MS, ECG
0, 1234
7.69, 1235
15.38, 1236
```

---

## 8. Dual Reset System

| Operation | Soft Reset (R) | Hard Reset (X) |
|-----------|:--------------:|:--------------:|
| Clear display buffers | ✅ | ✅ |
| Clear recording buffers | ❌ | ✅ |
| Baseline correction | ✅ | ❌ |
| Reset statistics | ✅ | ✅ |
| Disconnect BLE | ❌ | ✅ |
| Reset radar detection | ✅ | ✅ |
| State change | None | → SCANNING |
| Allowed during recording | ❌ | ✅ (stops first) |

---

## 9. Project Structure

```
Polar-Radar-Sync/
├── config/
│   ├── default.yaml          # Default configuration
│   └── user.yaml             # User overrides (git-ignored)
├── src/polar_sync/
│   ├── __init__.py
│   ├── __main__.py           # python -m polar_sync entry
│   ├── config.py             # YAML loader + deep merge
│   ├── state.py              # StateMachine + DeviceState + RecordingMode
│   ├── main.py               # QApplication entry point
│   ├── devices/
│   │   ├── __init__.py
│   │   ├── polar.py          # PolarCollector + DeviceManager
│   │   ├── radar.py          # RadarMonitor (UDP listener)
│   │   └── scanner.py        # DeviceScanner (BLE scan)
│   ├── signal/
│   │   ├── __init__.py
│   │   ├── buffer.py         # SignalBuffer (display ring + recording queue)
│   │   ├── reset.py          # soft_reset / hard_reset
│   │   └── quality.py        # QualityMonitor
│   ├── storage/
│   │   ├── __init__.py
│   │   ├── commands.py       # Write command dataclasses
│   │   ├── txt_writer.py     # TXTWriter (thread-safe text output)
│   │   └── hdf5_writer.py    # HDF5Writer (thread-safe HDF5 output)
│   ├── sync/
│   │   ├── __init__.py
│   │   ├── controller.py     # RecordingController
│   │   └── watchdog.py       # ConnectionWatchdog
│   └── ui/
│       ├── __init__.py
│       ├── main_window.py    # MainWindow
│       ├── widgets/
│       │   ├── control_bar.py
│       │   ├── device_panel.py   # BLE scan + per-device cards
│       │   ├── ecg_plot.py
│       │   ├── hr_plot.py
│       │   └── radar_panel.py
│       └── themes/
│           └── dark.py       # Catppuccin Mocha
├── tests/
│   ├── conftest.py           # Shared fixtures
│   ├── test_state.py
│   ├── test_buffer.py
│   ├── test_reset.py
│   ├── test_config.py
│   ├── test_quality.py
│   ├── test_controller.py
│   ├── test_device_manager.py
│   ├── test_scanner.py
│   ├── test_radar.py
│   ├── test_txt_writer.py
│   ├── test_hdf5_writer.py
│   └── test_watchdog.py
├── scripts/
│   └── run.py                # Quick launcher
├── pyproject.toml
└── README.md
```

---

## 10. Key Technical Parameters

| Parameter | Value |
|-----------|-------|
| ECG Sample Rate | 130 Hz |
| ECG Resolution | 14-bit ADC |
| Polar H10 MAC | `24:AC:AC:0B:D6:5E` |
| Radar UDP Port | 4098 |
| DCA1000 IP | `192.168.33.180` |
| Magic Word | `0201040306050807` |
| Stop Timeout | 2.0 s |
| Display Window | 10 s ECG, 300 pts HR |
| UI Refresh Rate | 30 Hz (33 ms) |
| Flush Interval | 2.0 s |
| Version | 2.2.0 |

---

## 11. Testing

```bash
cd D:\workspace\Polar-Radar-Sync
python -m pytest tests/ -v
```

104 unit tests covering:
- State machine transitions (8 tests)
- Signal buffer push/reset/drain/rate (7 tests)
- Soft and hard reset (2 tests)
- Config loading, merge, and persistence (7 tests)
- Signal quality detection (4 tests)
- Recording controller + WARMUP stability (20 tests)
- Device manager + PolarCollector (19 tests)
- Radar monitor lifecycle and detection (8 tests)
- Device scanner + Polar identification (7 tests)
- TXT writer lifecycle and format (8 tests)
- HDF5 writer structure and data (9 tests)
- Connection watchdog health (6 tests)

---

## 12. TODO

- [ ] Adapt `polar_python` BLE callback signatures to match real hardware
- [ ] Multi-device performance test (3+ Polar devices simultaneously)
- [ ] Integration test with real hardware + mmWave radar
- [ ] Error recovery: auto-reconnect on BLE disconnect during recording

---

## License

Private research tool. See project owner for access.
