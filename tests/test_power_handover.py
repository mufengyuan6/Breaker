"""PowerHandoverFSM 测试 — T-02"""

import pytest

from app.services.power_handover import PowerHandoverFSM, ProductionMode


class TestProductionMode:

    def test_states_exist(self):
        assert ProductionMode.DRAFT_PENDING.value == "draft_pending"
        assert ProductionMode.DRAFT_CONFIRMED.value == "draft_confirmed"
        assert ProductionMode.PRODUCTION_MODE.value == "production_mode"


class TestInitialState:

    def test_default_initial(self):
        fsm = PowerHandoverFSM()
        assert fsm.state == ProductionMode.DRAFT_PENDING

    def test_custom_initial(self):
        fsm = PowerHandoverFSM(initial_state=ProductionMode.DRAFT_CONFIRMED)
        assert fsm.state == ProductionMode.DRAFT_CONFIRMED


class TestTransitions:

    def test_draft_pending_to_confirmed(self):
        fsm = PowerHandoverFSM()
        checkpoint = fsm.transition("confirm_draft")
        assert fsm.state == ProductionMode.DRAFT_CONFIRMED
        assert checkpoint["from_state"] == "draft_pending"
        assert checkpoint["to_state"] == "draft_confirmed"
        assert checkpoint["event"] == "confirm_draft"

    def test_draft_confirmed_to_production(self):
        fsm = PowerHandoverFSM(initial_state=ProductionMode.DRAFT_CONFIRMED)
        fsm.transition("start_production")
        assert fsm.state == ProductionMode.PRODUCTION_MODE

    def test_draft_confirmed_edit_back(self):
        fsm = PowerHandoverFSM(initial_state=ProductionMode.DRAFT_CONFIRMED)
        fsm.transition("edit_draft")
        assert fsm.state == ProductionMode.DRAFT_PENDING

    def test_production_pause_back(self):
        fsm = PowerHandoverFSM(initial_state=ProductionMode.PRODUCTION_MODE)
        fsm.transition("pause_production")
        assert fsm.state == ProductionMode.DRAFT_CONFIRMED

    def test_full_roundtrip(self):
        """完整状态流转：draft→confirm→production→pause→edit→confirm"""
        fsm = PowerHandoverFSM()
        assert fsm.state == ProductionMode.DRAFT_PENDING

        fsm.transition("confirm_draft")
        assert fsm.state == ProductionMode.DRAFT_CONFIRMED

        fsm.transition("start_production")
        assert fsm.state == ProductionMode.PRODUCTION_MODE

        fsm.transition("pause_production")
        assert fsm.state == ProductionMode.DRAFT_CONFIRMED

        fsm.transition("edit_draft")
        assert fsm.state == ProductionMode.DRAFT_PENDING

        fsm.transition("confirm_draft")
        assert fsm.state == ProductionMode.DRAFT_CONFIRMED

    def test_invalid_transition_raises(self):
        fsm = PowerHandoverFSM()
        with pytest.raises(ValueError, match="Invalid transition"):
            fsm.transition("start_production")  # 不能从 DRAFT_PENDING 直接到 PRODUCTION

    def test_invalid_event_raises(self):
        fsm = PowerHandoverFSM()
        with pytest.raises(ValueError):
            fsm.transition("nonexistent_event")


class TestAIBehavior:

    def test_draft_pending_ai_center(self):
        fsm = PowerHandoverFSM()
        behavior = fsm.get_ai_behavior()
        assert behavior["dialog_position"] == "center"
        assert behavior["proactivity"] == "high"

    def test_draft_confirmed_ai_right(self):
        fsm = PowerHandoverFSM(initial_state=ProductionMode.DRAFT_CONFIRMED)
        behavior = fsm.get_ai_behavior()
        assert behavior["dialog_position"] == "right"
        assert behavior["proactivity"] == "low"

    def test_production_mode_ai_standby(self):
        fsm = PowerHandoverFSM(initial_state=ProductionMode.PRODUCTION_MODE)
        behavior = fsm.get_ai_behavior()
        assert behavior["dialog_position"] == "right"
        assert behavior["proactivity"] == "standby"

    def test_behavior_updates_after_transition(self):
        fsm = PowerHandoverFSM()
        assert fsm.get_ai_behavior()["dialog_position"] == "center"
        fsm.transition("confirm_draft")
        assert fsm.get_ai_behavior()["dialog_position"] == "right"


class TestAvailableEvents:

    def test_draft_pending_events(self):
        fsm = PowerHandoverFSM()
        events = fsm.get_available_events()
        assert "confirm_draft" in events
        assert "edit_draft" not in events

    def test_draft_confirmed_events(self):
        fsm = PowerHandoverFSM(initial_state=ProductionMode.DRAFT_CONFIRMED)
        events = fsm.get_available_events()
        assert "start_production" in events
        assert "edit_draft" in events

    def test_production_mode_events(self):
        fsm = PowerHandoverFSM(initial_state=ProductionMode.PRODUCTION_MODE)
        events = fsm.get_available_events()
        assert "pause_production" in events
        assert "confirm_draft" not in events


class TestHelperMethods:

    def test_is_ai_leading(self):
        fsm = PowerHandoverFSM()
        assert fsm.is_ai_leading() is True
        fsm.transition("confirm_draft")
        assert fsm.is_ai_leading() is False
        fsm.transition("start_production")
        assert fsm.is_ai_leading() is False

    def test_is_production_active(self):
        fsm = PowerHandoverFSM()
        assert fsm.is_production_active() is False
        fsm.transition("confirm_draft")
        fsm.transition("start_production")
        assert fsm.is_production_active() is True


class TestCheckpoints:

    def test_checkpoint_accumulates(self):
        fsm = PowerHandoverFSM()
        fsm.transition("confirm_draft", {"reason": "用户满意"})
        fsm.transition("start_production")
        assert len(fsm.checkpoints) == 2
        assert fsm.checkpoints[0]["user_input"] == {"reason": "用户满意"}
        assert fsm.checkpoints[1]["user_input"] == {}

    def test_reset_clears_checkpoints(self):
        fsm = PowerHandoverFSM()
        fsm.transition("confirm_draft")
        assert len(fsm.checkpoints) == 1
        fsm.reset()
        assert len(fsm.checkpoints) == 0
        assert fsm.state == ProductionMode.DRAFT_PENDING


class TestTraceIntegration:

    def test_trace_manager_called(self):
        recorded = []

        class MockTrace:
            def record_checkpoint(self, cp):
                recorded.append(cp)

        trace = MockTrace()
        fsm = PowerHandoverFSM(trace_manager=trace)
        fsm.transition("confirm_draft", {"reason": "via trace"})
        assert len(recorded) == 1
        assert recorded[0]["event"] == "confirm_draft"
        assert recorded[0]["from_state"] == "draft_pending"