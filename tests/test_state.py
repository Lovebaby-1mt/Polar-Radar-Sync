"""Tests for StateMachine."""
import pytest
from polar_sync.state import DeviceState, StateMachine


class TestStateMachine:
    def test_initial_state(self):
        sm = StateMachine()
        assert sm.state == DeviceState.SCANNING

    def test_valid_transition(self):
        sm = StateMachine()
        assert sm.transition(DeviceState.WARMUP)
        assert sm.state == DeviceState.WARMUP

    def test_invalid_transition(self):
        sm = StateMachine()
        assert not sm.transition(DeviceState.RECORDING)  # can't skip to recording

    def test_hard_reset_from_any(self):
        for state in DeviceState:
            if state == DeviceState.SCANNING:
                continue
            sm = StateMachine(state)
            sm.hard_reset()
            assert sm.state == DeviceState.SCANNING

    def test_soft_reset_allowed_states(self):
        sm = StateMachine()
        assert not sm.can_soft_reset()  # SCANNING
        sm.transition(DeviceState.WARMUP)
        assert sm.can_soft_reset()
        sm.transition(DeviceState.READY)
        assert sm.can_soft_reset()
        sm.transition(DeviceState.ARMED)
        assert sm.can_soft_reset()
        sm.transition(DeviceState.RECORDING)
        assert not sm.can_soft_reset()  # recording

    def test_transition_callback(self):
        events = []
        sm = StateMachine()
        sm.on_transition.append(lambda e: events.append(e))
        sm.transition(DeviceState.WARMUP)
        assert len(events) == 1
        assert events[0].from_state == DeviceState.SCANNING
        assert events[0].to_state == DeviceState.WARMUP

    def test_full_sync_flow(self):
        sm = StateMachine()
        assert sm.transition(DeviceState.WARMUP)
        assert sm.transition(DeviceState.READY)
        assert sm.transition(DeviceState.ARMED)
        assert sm.transition(DeviceState.RECORDING)
        assert sm.transition(DeviceState.READY)  # stop
        assert sm.transition(DeviceState.ARMED)  # re-arm

    def test_manual_rec_flow(self):
        sm = StateMachine()
        sm.transition(DeviceState.WARMUP)
        sm.transition(DeviceState.READY)
        assert sm.transition(DeviceState.RECORDING)  # manual REC
        assert sm.transition(DeviceState.READY)  # stop
