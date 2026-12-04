"""Versioned command and event shapes with finite result codes."""

from __future__ import annotations

import uuid

import pytest

from bt_api_run_contracts import (
    ALL_TARGET_COMMAND_ACTIONS,
    RESULT_CODES,
    ClientType,
    CommandAction,
    CommandOutcome,
    CommandStatus,
    CommandStep,
    EventKind,
    RuntimeCommand,
    RuntimeContractError,
    RuntimeEvent,
    UnitState,
)


def _uuid():
    return str(uuid.uuid4())


def test_command_round_trips_and_write_actions_require_a_reason():
    command = RuntimeCommand(
        command_id=_uuid(),
        action=CommandAction.STOP,
        unit_name="rb_ma_direct",
        reason="operator stop",
        actor="alice",
        client=ClientType.CLI,
        requested_at_utc="2026-11-15T10:00:00+00:00",
        parameters={"force": False},
    )
    mapping = command.to_mapping()
    assert RuntimeCommand.from_mapping(mapping) == command
    assert mapping["action"] == "stop"
    assert mapping["status"] is None

    for blank_reason in ("", "   ", "\u3000\u3000", 123):
        with pytest.raises(RuntimeContractError) as caught:
            RuntimeCommand(
                command_id=_uuid(),
                action=CommandAction.START,
                unit_name="rb_ma_direct",
                reason=blank_reason,  # type: ignore[arg-type]
                actor="alice",
                client=ClientType.CLI,
                requested_at_utc="2026-11-15T10:00:00+00:00",
            )
        assert caught.value.code == "invalid_reason"

    unicode_reason = "  盘后例行停机 v1  "
    preserved = RuntimeCommand(
        command_id=_uuid(),
        action=CommandAction.STOP,
        unit_name="rb_ma_direct",
        reason=unicode_reason,
        actor="alice",
        client=ClientType.CLI,
        requested_at_utc="2026-11-15T10:00:00+00:00",
    )
    assert preserved.reason == unicode_reason
    assert ALL_TARGET_COMMAND_ACTIONS == frozenset(
        {CommandAction.STOP, CommandAction.STATUS, CommandAction.AUDIT}
    )

    # Read-only commands do not mutate state and need no reason.
    read = RuntimeCommand(
        command_id=_uuid(),
        action=CommandAction.STATUS,
        unit_name=None,
        reason="",
        actor="alice",
        client=ClientType.CLI,
        requested_at_utc="2026-11-15T10:00:00+00:00",
    )
    assert read.reason == ""


def test_command_id_target_and_action_are_finite():
    with pytest.raises(RuntimeContractError) as caught:
        RuntimeCommand(
            command_id="not-a-uuid",
            action=CommandAction.START,
            unit_name="u",
            reason="r",
            actor="a",
            client=ClientType.CLI,
            requested_at_utc="2026-11-15T10:00:00+00:00",
        )
    assert caught.value.code == "invalid_command_id"

    with pytest.raises(RuntimeContractError) as caught:
        RuntimeCommand(
            command_id=_uuid(),
            action=CommandAction.START,
            unit_name=None,
            reason="r",
            actor="a",
            client=ClientType.CLI,
            requested_at_utc="2026-11-15T10:00:00+00:00",
        )
    assert caught.value.code == "invalid_target"

    # ``stop --all`` is represented by a null target.
    all_stop = RuntimeCommand(
        command_id=_uuid(),
        action=CommandAction.STOP,
        unit_name=None,
        reason="all",
        actor="a",
        client=ClientType.CLI,
        requested_at_utc="2026-11-15T10:00:00+00:00",
    )
    assert all_stop.unit_name is None

    with pytest.raises(RuntimeContractError) as caught:
        RuntimeCommand(
            command_id=_uuid(),
            action="launch",  # type: ignore[arg-type]
            unit_name="u",
            reason="r",
            actor="a",
            client=ClientType.CLI,
            requested_at_utc="2026-11-15T10:00:00+00:00",
        )
    assert caught.value.code == "unknown_action"


def test_command_parameters_never_carry_secret_material():
    with pytest.raises(RuntimeContractError) as caught:
        RuntimeCommand(
            command_id=_uuid(),
            action=CommandAction.START,
            unit_name="u",
            reason="r",
            actor="a",
            client=ClientType.CLI,
            requested_at_utc="2026-11-15T10:00:00+00:00",
            parameters={"SIMNOW_PASSWORD": "x"},
        )
    assert caught.value.code == "secret_field_rejected"

    with pytest.raises(RuntimeContractError) as caught:
        RuntimeCommand(
            command_id=_uuid(),
            action=CommandAction.START,
            unit_name="u",
            reason="r",
            actor="a",
            client=ClientType.CLI,
            requested_at_utc="2026-11-15T10:00:00+00:00",
            parameters={"nested": {"api_key": "x"}},
        )
    assert caught.value.code == "secret_field_rejected"


def test_command_mapping_rejects_unknown_fields_and_non_utc_times():
    command = RuntimeCommand(
        command_id=_uuid(),
        action=CommandAction.START,
        unit_name="u",
        reason="r",
        actor="a",
        client=ClientType.CLI,
        requested_at_utc="2026-11-15T10:00:00+00:00",
    )
    mapping = command.to_mapping()
    mapping["extra"] = 1
    with pytest.raises(RuntimeContractError) as caught:
        RuntimeCommand.from_mapping(mapping)
    assert caught.value.code == "unknown_field"

    with pytest.raises(RuntimeContractError) as caught:
        RuntimeCommand(
            command_id=_uuid(),
            action=CommandAction.START,
            unit_name="u",
            reason="r",
            actor="a",
            client=ClientType.CLI,
            requested_at_utc="2026-11-15T10:00:00",
        )
    assert caught.value.code == "invalid_type"

    for bad_utc in ("2026-11-15Q10:00:00+00:00", "2026-11-15 10:00:00+00:00", "20261115T100000Z"):
        with pytest.raises(RuntimeContractError) as caught_sep:
            RuntimeCommand(
                command_id=_uuid(),
                action=CommandAction.START,
                unit_name="u",
                reason="r",
                actor="a",
                client=ClientType.CLI,
                requested_at_utc=bad_utc,
            )
        assert caught_sep.value.code == "invalid_type"

    assert (
        RuntimeCommand(
            command_id=_uuid(),
            action=CommandAction.START,
            unit_name="u",
            reason="r",
            actor="a",
            client=ClientType.CLI,
            requested_at_utc="2026-11-15T10:00:00Z",
        ).requested_at_utc
        == "2026-11-15T10:00:00Z"
    )


def test_result_codes_are_finite_and_outcomes_refuse_invented_codes():
    assert "started" in RESULT_CODES
    assert "stopped" in RESULT_CODES
    assert "budget_unproven" in RESULT_CODES
    assert "pause_requires_gateway" in RESULT_CODES
    assert "gateway_control_port_unavailable" in RESULT_CODES
    # 66.07: the Runtime acts only as a delegated operator's limited proxy.
    for code in (
        "gateway_control_proof_unavailable",
        "gateway_control_proof_expired",
        "gateway_control_proof_malformed",
        "gateway_control_operator_denied",
        "gateway_control_operation_denied",
    ):
        assert code in RESULT_CODES
    assert "process_identity_unverifiable" in RESULT_CODES

    with pytest.raises(RuntimeContractError) as caught:
        CommandOutcome(
            command_id=_uuid(),
            action=CommandAction.STOP,
            unit_name="u",
            status=CommandStatus.APPLIED,
            code="definitely_not_a_code",
            state=UnitState.STOPPED,
        )
    assert caught.value.code == "unknown_result_code"


def test_outcome_and_steps_are_versioned_shapes():
    command_id = _uuid()
    outcome = CommandOutcome(
        command_id=command_id,
        action=CommandAction.RESTART,
        unit_name="u",
        status=CommandStatus.APPLIED,
        code="restarted",
        state=UnitState.STARTING,
        detail={"stop_code": "stopped"},
        steps=(
            CommandStep(
                name="stop",
                code="stopped",
                at_utc="2026-11-15T10:00:00+00:00",
                detail={},
            ),
            CommandStep(
                name="start",
                code="started",
                at_utc="2026-11-15T10:00:01+00:00",
                detail={},
            ),
        ),
    )
    mapping = outcome.to_mapping()
    assert CommandOutcome.from_mapping(mapping) == outcome
    assert mapping["steps"][0]["name"] == "stop"

    with pytest.raises(RuntimeContractError) as caught:
        CommandStep(name="", code="stopped", at_utc="2026-11-15T10:00:00+00:00", detail={})
    assert caught.value.code == "empty_value"


def test_events_are_bounded_secret_free_and_finite():
    event = RuntimeEvent(
        sequence=7,
        kind=EventKind.ESCALATION_STEP,
        unit_name="u",
        command_id=_uuid(),
        at_utc="2026-11-15T10:00:00+00:00",
        code="graceful_timeout",
        detail={"step": "E2"},
    )
    assert RuntimeEvent.from_mapping(event.to_mapping()) == event

    with pytest.raises(RuntimeContractError) as caught:
        RuntimeEvent(
            sequence=-1,
            kind=EventKind.TAKEOVER,
            unit_name="u",
            command_id=None,
            at_utc="2026-11-15T10:00:00+00:00",
            code=None,
            detail={},
        )
    assert caught.value.code == "invalid_event"

    with pytest.raises(RuntimeContractError) as caught:
        RuntimeEvent(
            sequence=0,
            kind=EventKind.TAKEOVER,
            unit_name="u",
            command_id=None,
            at_utc="2026-11-15T10:00:00+00:00",
            code=None,
            detail={"token": "x"},
        )
    assert caught.value.code == "secret_field_rejected"

    with pytest.raises(RuntimeContractError) as caught:
        RuntimeEvent(
            sequence=0,
            kind=EventKind.TAKEOVER,
            unit_name="u",
            command_id=None,
            at_utc="2026-11-15T10:00:00+00:00",
            code=None,
            detail={"text": "line\nbreak"},
        )
    assert caught.value.code == "value_not_json_safe"

    with pytest.raises(RuntimeContractError) as caught:
        RuntimeEvent(
            sequence=0,
            kind=EventKind.TAKEOVER,
            unit_name="u",
            command_id=None,
            at_utc="2026-11-15T10:00:00+00:00",
            code="invented",
            detail={},
        )
    assert caught.value.code == "unknown_result_code"

    with pytest.raises(RuntimeContractError) as bad_state:
        CommandOutcome(
            command_id=_uuid(),
            action=CommandAction.STOP,
            unit_name="u",
            status=CommandStatus.APPLIED,
            code="stopped",
            state="STOPPED",  # type: ignore[arg-type]
        )
    assert bad_state.value.code == "invalid_state"
    assert "unit state" in str(bad_state.value).lower()


def test_command_and_event_dtos_isolate_nested_mappings_and_bound_steps_sequence():
    raw_params = {"targets": ["a", "b"], "meta": {"attempt": 1}}
    cmd = RuntimeCommand(
        command_id=_uuid(),
        action=CommandAction.START,
        unit_name="u",
        reason="start",
        actor="alice",
        client=ClientType.CLI,
        requested_at_utc="2026-11-15T10:00:00+00:00",
        parameters=raw_params,
    )
    raw_params["targets"].append("tamper_in")
    cmd.parameters["targets"].append("tamper_attr")
    cmd.to_mapping()["parameters"]["meta"]["attempt"] = 99
    assert cmd.parameters == {"targets": ["a", "b"], "meta": {"attempt": 1}}

    step = CommandStep(
        name="stop",
        code="stopped",
        at_utc="2026-11-15T10:00:00+00:00",
        detail={"items": [1, 2]},
    )
    step.detail["items"].append(3)
    step.to_mapping()["detail"]["items"].append(4)
    assert step.detail == {"items": [1, 2]}

    outcome = CommandOutcome(
        command_id=_uuid(),
        action=CommandAction.STOP,
        unit_name="u",
        status=CommandStatus.APPLIED,
        code="stopped",
        state=UnitState.STOPPED,
        detail={"nested": {"ok": True}},
        steps=[step],  # type: ignore[arg-type]
    )
    outcome.detail["nested"]["ok"] = False
    outcome.to_mapping()["steps"][0]["detail"]["items"].append(99)
    assert outcome.detail == {"nested": {"ok": True}}
    assert outcome.steps[0].detail == {"items": [1, 2]}

    event = RuntimeEvent(
        sequence=2 ** 63 - 1,
        kind=EventKind.STOP_STEP,
        unit_name="u",
        command_id=None,
        at_utc="2026-11-15T10:00:00+00:00",
        code="stopped",
        detail={"flags": ["clean"]},
    )
    event.detail["flags"].append("dirty")
    event.to_mapping()["detail"]["flags"].append("dirty2")
    assert event.detail == {"flags": ["clean"]}

    with pytest.raises(RuntimeContractError) as bad_steps_type:
        CommandOutcome(
            command_id=_uuid(),
            action=CommandAction.STOP,
            unit_name="u",
            status=CommandStatus.APPLIED,
            code="stopped",
            state=UnitState.STOPPED,
            steps=123,  # type: ignore[arg-type]
        )
    assert bad_steps_type.value.code == "invalid_type"

    with pytest.raises(RuntimeContractError) as too_many_steps:
        CommandOutcome(
            command_id=_uuid(),
            action=CommandAction.STOP,
            unit_name="u",
            status=CommandStatus.APPLIED,
            code="stopped",
            state=UnitState.STOPPED,
            steps=tuple(step for _ in range(257)),
        )
    assert too_many_steps.value.code == "invalid_command"

    with pytest.raises(RuntimeContractError) as seq_overflow:
        RuntimeEvent(
            sequence=2 ** 63,
            kind=EventKind.STOP_STEP,
            unit_name="u",
            command_id=None,
            at_utc="2026-11-15T10:00:00+00:00",
            code=None,
            detail={},
        )
    assert seq_overflow.value.code == "invalid_event"


def test_command_step_outcome_and_event_equality_are_type_exact_and_zero_thaw(monkeypatch):
    import dataclasses
    import bt_api_run_contracts.commands as commands_mod

    cid = _uuid()
    cmd_bool = RuntimeCommand(
        command_id=cid,
        action=CommandAction.START,
        unit_name="u",
        reason="r",
        actor="alice",
        client=ClientType.CLI,
        requested_at_utc="2026-11-15T10:00:00Z",
        parameters={"force": True, "ratio": 1.0, "zero": 0.0},
    )
    cmd_same = dataclasses.replace(cmd_bool)
    cmd_int = dataclasses.replace(cmd_bool, parameters={"force": 1, "ratio": 1.0, "zero": 0.0})
    cmd_ratio_int = dataclasses.replace(
        cmd_bool, parameters={"force": True, "ratio": 1, "zero": 0.0}
    )
    cmd_neg_zero = dataclasses.replace(
        cmd_bool, parameters={"force": True, "ratio": 1.0, "zero": -0.0}
    )

    step_true = CommandStep(
        name="s1", code="stopped", at_utc="2026-11-15T10:00:00Z", detail={"ok": True}
    )
    step_one = CommandStep(
        name="s1", code="stopped", at_utc="2026-11-15T10:00:00Z", detail={"ok": 1}
    )

    out_true = CommandOutcome(
        command_id=cid,
        action=CommandAction.STOP,
        unit_name="u",
        status=CommandStatus.APPLIED,
        code="stopped",
        state=UnitState.STOPPED,
        detail={"flag": False},
        steps=(step_true,),
    )
    out_step_diff = CommandOutcome(
        command_id=cid,
        action=CommandAction.STOP,
        unit_name="u",
        status=CommandStatus.APPLIED,
        code="stopped",
        state=UnitState.STOPPED,
        detail={"flag": False},
        steps=(step_one,),
    )
    out_detail_diff = CommandOutcome(
        command_id=cid,
        action=CommandAction.STOP,
        unit_name="u",
        status=CommandStatus.APPLIED,
        code="stopped",
        state=UnitState.STOPPED,
        detail={"flag": 0},
        steps=(step_true,),
    )

    evt_pos = RuntimeEvent(
        sequence=1,
        kind=EventKind.STOP_STEP,
        unit_name="u",
        command_id=cid,
        at_utc="2026-11-15T10:00:00Z",
        code="stopped",
        detail={"delta": 0.0, "items": [1]},
    )
    evt_neg = RuntimeEvent(
        sequence=1,
        kind=EventKind.STOP_STEP,
        unit_name="u",
        command_id=cid,
        at_utc="2026-11-15T10:00:00Z",
        code="stopped",
        detail={"delta": -0.0, "items": [1]},
    )
    evt_float_item = RuntimeEvent(
        sequence=1,
        kind=EventKind.STOP_STEP,
        unit_name="u",
        command_id=cid,
        at_utc="2026-11-15T10:00:00Z",
        code="stopped",
        detail={"delta": 0.0, "items": [1.0]},
    )

    def _forbid_thaw(_value):
        raise AssertionError("DTO __eq__ must not thaw frozen mappings")

    monkeypatch.setattr(commands_mod, "thaw_json_mapping", _forbid_thaw)
    assert cmd_bool == cmd_same
    assert cmd_bool != cmd_int
    assert cmd_bool != cmd_ratio_int
    assert cmd_bool != cmd_neg_zero
    assert step_true == CommandStep(
        name="s1", code="stopped", at_utc="2026-11-15T10:00:00Z", detail={"ok": True}
    )
    assert step_true != step_one
    assert "ok" not in repr(step_true)
    assert repr(step_true) == "CommandStep(name='s1', code='stopped')"
    assert out_true != out_step_diff
    assert out_true != out_detail_diff
    assert evt_pos != evt_neg
    assert evt_pos != evt_float_item

    for bad_event_kwargs in (
        {"unit_name": ""},
        {"unit_name": 123},
        {"at_utc": ""},
        {"at_utc": "not-utc"},
        {"at_utc": "2026-11-15 10:00:00Z"},
    ):
        payload = {
            "sequence": 1,
            "kind": "stop_step",
            "unit_name": "u",
            "command_id": None,
            "at_utc": "2026-11-15T10:00:00Z",
            "code": None,
            "detail": {},
        }
        payload.update(bad_event_kwargs)
        with pytest.raises(RuntimeContractError) as evt_err:
            RuntimeEvent.from_mapping(payload)
        assert evt_err.value.code == "invalid_event"
