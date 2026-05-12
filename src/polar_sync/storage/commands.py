"""Shared write command types for storage writers."""

from __future__ import annotations


class WriteCmd:
    pass


class WriteECG(WriteCmd):
    __slots__ = ("device", "samples", "timestamp")
    def __init__(self, device: str, timestamp: float, samples: list[float]):
        self.device = device
        self.timestamp = timestamp
        self.samples = samples


class WriteHR(WriteCmd):
    __slots__ = ("bpm", "device", "rris", "timestamp")
    def __init__(self, device: str, timestamp: float, bpm: float, rris: list[float]):
        self.device = device
        self.timestamp = timestamp
        self.bpm = bpm
        self.rris = rris


class WriteEvent(WriteCmd):
    __slots__ = ("event",)
    def __init__(self, event: str):
        self.event = event


class Flush(WriteCmd):
    pass


class Close(WriteCmd):
    pass
