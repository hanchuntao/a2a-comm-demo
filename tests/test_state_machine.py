"""测试工单状态机。"""

from src.state.state_machine import TicketStateMachine, TicketState


def test_initial_state():
    sm = TicketStateMachine("T001")
    assert sm.state == TicketState.RECEIVED


def test_transition_triggers_message():
    sm = TicketStateMachine("T001")
    assert sm.transition(TicketState.DRAFTED) is True
    assert sm.get_required_message_type() == "draft.created"


def test_transition_no_trigger():
    sm = TicketStateMachine("T001")
    assert sm.transition(TicketState.IN_REVIEW) is False


def test_block():
    sm = TicketStateMachine("T001")
    assert not sm.is_blocked()
    sm.block("MISSING_COMPENSATION_HISTORY")
    assert sm.is_blocked()


def test_invalidate_message():
    sm = TicketStateMachine("T001")
    sm.invalidate_message("msg_abc123")
    assert "msg_abc123" in sm.invalidated_messages
