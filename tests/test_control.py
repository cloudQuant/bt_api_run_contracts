"""Local control interface contract: operations, request shape and bounds."""

from __future__ import annotations

import json

import pytest
from bt_api_run_contracts import (
    CONTROL_ENDPOINT,
    CONTROL_OPERATION_NAMES,
    CONTROL_OPERATIONS,
    CONTROL_REQUEST_SCHEMA,
    MAX_CONTROL_CONFIRMATION_BYTES,
    MAX_CONTROL_CONFIRMATION_LENGTH,
    MAX_CONTROL_PARAMETERS,
    MAX_CONTROL_REQUEST_BYTES,
    ControlOperation,
    ControlRequest,
    RuntimeContractError,
    control_operation_spec,
    is_write_operation,
    parse_control_request,
)

COMMAND_ID = "5f0f0f4c-2a1f-4d7b-9b2e-0a1b2c3d4e5f"


def _code(fn, *args, **kwargs):
    with pytest.raises(RuntimeContractError) as caught:
        fn(*args, **kwargs)
    return caught.value.code


def _request(**overrides):
    payload = {
        "schema": CONTROL_REQUEST_SCHEMA,
        "operation": "runtime.unit.start",
        "unit": "alpha",
        "parameters": {},
        "command_id": COMMAND_ID,
        "reason": "test start",
        "confirm": None,
        "all_units": False,
    }
    payload.update(overrides)
    return payload


def test_the_operation_registry_is_finite_and_names_the_plan_operations():
    assert CONTROL_ENDPOINT == "/v1/control"
    assert len(ControlOperation) == 17
    assert CONTROL_OPERATION_NAMES == frozenset(item.value for item in ControlOperation)
    expected = {
        "runtime.units.list",
        "runtime.unit.status",
        "runtime.unit.metadata",
        "runtime.unit.start",
        "runtime.unit.stop",
        "runtime.unit.restart",
        "runtime.unit.pause",
        "runtime.unit.resume",
        "runtime.unit.logs",
        "runtime.unit.init",
        "runtime.unit.adopt",
        "runtime.unit.register",
        "runtime.unit.unregister",
        "runtime.commands.get",
        "runtime.commands.audit",
        "runtime.events.read",
        "runtime.server.info",
    }
    assert set(CONTROL_OPERATIONS) == {ControlOperation(name) for name in expected}
    assert control_operation_spec("runtime.unit.start").action == "start"
    assert control_operation_spec("runtime.unit.start").write is True
    assert control_operation_spec("runtime.units.list").write is False
    assert control_operation_spec("runtime.unit.init").minimum_role.value == "admin"
    assert control_operation_spec("runtime.unit.stop").allows_all_units is True
    assert control_operation_spec("runtime.unit.start").allows_all_units is True
    assert control_operation_spec("runtime.unit.start").minimum_role.value == "operator"
    assert control_operation_spec("runtime.unknown") is None
    assert control_operation_spec(None) is None
    assert is_write_operation("runtime.unit.stop") is True
    assert is_write_operation("runtime.units.list") is False


def test_request_roundtrips_and_carries_no_identity():
    request = ControlRequest.from_mapping(_request())
    mapping = request.to_mapping()
    assert mapping == _request()
    assert set(mapping) == {
        "schema",
        "operation",
        "unit",
        "parameters",
        "command_id",
        "reason",
        "confirm",
        "all_units",
    }
    # No payload field can name an actor, a role or a credential.
    assert "operator" not in mapping
    assert "role" not in mapping
    assert "token" not in mapping


def test_unknown_fields_schema_and_operations_are_refused():
    assert _code(ControlRequest.from_mapping, _request(extra=1)) == "unknown_field"
    wrong_schema = _request(schema="bt_api_run_contracts.control/v2")
    assert _code(ControlRequest.from_mapping, wrong_schema) == "unsupported_schema_version"
    missing = _request()
    del missing["schema"]
    assert _code(ControlRequest.from_mapping, missing) == "unsupported_schema_version"
    assert _code(ControlRequest.from_mapping, _request(operation="runtime.nope")) == (
        "unknown_action"
    )
    assert _code(ControlRequest.from_mapping, []) == "invalid_command"


def test_unit_targets_follow_the_operation():
    assert _code(ControlRequest.from_mapping, _request(operation="runtime.units.list")) == (
        "invalid_target"
    )
    assert _code(ControlRequest.from_mapping, _request(unit=None)) == "invalid_target"
    assert _code(
        ControlRequest.from_mapping,
        _request(operation="runtime.unit.stop", unit=None),
    ) == "invalid_target"
    assert _code(
        ControlRequest.from_mapping,
        _request(operation="runtime.unit.stop", unit="alpha", all_units=True),
    ) == "invalid_parameter"
    stopped_all = ControlRequest.from_mapping(
        _request(operation="runtime.unit.stop", unit=None, all_units=True)
    )
    assert stopped_all.unit_name is None and stopped_all.all_units is True
    assert stopped_all.is_aggregate_target is True
    started_all = ControlRequest.from_mapping(
        _request(operation="runtime.unit.start", unit=None, all_units=True)
    )
    assert started_all.unit_name is None and started_all.all_units is True
    assert started_all.is_aggregate_target is True
    single_start = ControlRequest.from_mapping(_request())
    assert single_start.is_aggregate_target is False
    assert _code(
        ControlRequest.from_mapping,
        _request(operation="runtime.unit.start", unit="alpha", all_units=True),
    ) == "invalid_parameter"
    assert _code(
        ControlRequest.from_mapping,
        _request(operation="runtime.units.list", unit=None, all_units=True),
    ) == "invalid_parameter"
    assert _code(
        ControlRequest.from_mapping,
        _request(operation="runtime.units.list", all_units=True),
    ) == "invalid_target"
    assert _code(ControlRequest.from_mapping, _request(all_units="yes")) == "invalid_parameter"
    # A read may omit the unit; register may target every configured unit.
    assert ControlRequest.from_mapping(_request(operation="runtime.unit.status", unit=None))
    assert ControlRequest.from_mapping(
        _request(operation="runtime.unit.register", unit=None, command_id=COMMAND_ID)
    )
    assert _code(
        ControlRequest.from_mapping,
        _request(operation="runtime.unit.status", unit="x" * 65),
    ) == "invalid_target"


def test_writes_require_reason_and_a_client_command_id():
    assert _code(ControlRequest.from_mapping, _request(reason="")) == "invalid_reason"
    assert _code(ControlRequest.from_mapping, _request(reason="   ")) == "invalid_reason"
    assert _code(ControlRequest.from_mapping, _request(reason="x" * 257)) == "invalid_reason"
    assert (
        _code(
            ControlRequest.from_mapping,
            _request(
                operation="runtime.unit.stop",
                unit=None,
                all_units=True,
                command_id=None,
            ),
        )
        == "invalid_command_id"
    )
    assert _code(ControlRequest.from_mapping, _request(command_id=None)) == "invalid_command_id"
    assert _code(ControlRequest.from_mapping, _request(command_id="not-a-uuid")) == (
        "invalid_command_id"
    )
    # Reads need neither a reason nor a command id.
    read = ControlRequest.from_mapping(
        _request(operation="runtime.units.list", unit=None, command_id=None, reason="")
    )
    assert read.reason == "" and read.command_id is None


def test_confirmation_and_parameter_bounds_are_enforced():
    assert MAX_CONTROL_CONFIRMATION_LENGTH == 256
    assert MAX_CONTROL_CONFIRMATION_BYTES == 512
    cjk_confirm = "确" * 100
    assert ControlRequest.from_mapping(_request(confirm=cjk_confirm)).confirm == cjk_confirm
    assert _code(ControlRequest.from_mapping, _request(confirm="x" * 257)) == (
        "invalid_parameter"
    )
    assert _code(ControlRequest.from_mapping, _request(confirm="确" * 171)) == (
        "invalid_parameter"
    )
    too_many = {"p{}".format(index): index for index in range(MAX_CONTROL_PARAMETERS + 1)}
    assert _code(ControlRequest.from_mapping, _request(parameters=too_many)) == (
        "invalid_parameter"
    )
    assert _code(
        ControlRequest.from_mapping, _request(parameters={"password": "x"})
    ) == "secret_field_rejected"
    assert _code(
        ControlRequest.from_mapping, _request(parameters={"nested": {"api_key": "x"}})
    ) == "secret_field_rejected"
    for secret_key in ("api-key", "X-API-Key", "private-key", "privateKey", "passphrase"):
        assert (
            _code(ControlRequest.from_mapping, _request(parameters={secret_key: "x"}))
            == "secret_field_rejected"
        )
    over_budget = {"k{}".format(index): list(range(30)) for index in range(10)}
    assert (
        _code(ControlRequest.from_mapping, _request(parameters=over_budget))
        == "value_not_json_safe"
    )
    assert _code(ControlRequest.from_mapping, _request(parameters={"bad": {1, 2}})) == (
        "value_not_json_safe"
    )
    accepted = ControlRequest.from_mapping(
        _request(parameters={"force": True, "expected_version": 3, "cause": "runtime_stop"})
    )
    assert accepted.parameters == {
        "force": True,
        "expected_version": 3,
        "cause": "runtime_stop",
    }


def test_json_parsing_rejects_duplicates_constants_and_oversized_bodies():
    body = json.dumps(_request()).encode("utf-8")
    assert parse_control_request(body).operation is ControlOperation.UNIT_START
    assert _code(parse_control_request, b"{") == "invalid_command"
    assert _code(parse_control_request, b"[]") == "invalid_command"
    assert _code(parse_control_request, b"\xff") == "invalid_utf8"
    assert _code(parse_control_request, b"x" * (MAX_CONTROL_REQUEST_BYTES + 1)) == (
        "input_too_large"
    )
    assert _code(parse_control_request, "x" * (MAX_CONTROL_REQUEST_BYTES + 1)) == (
        "input_too_large"
    )
    duplicate = '{"schema": "%s", "schema": "%s"}' % (
        CONTROL_REQUEST_SCHEMA,
        CONTROL_REQUEST_SCHEMA,
    )
    assert _code(parse_control_request, duplicate) == "duplicate_key"
    constant = json.dumps(_request()).replace('"parameters": {}', '"parameters": {"n": NaN}')
    assert _code(parse_control_request, constant) == "value_not_json_safe"
    overflow_float = json.dumps(_request()).replace(
        '"all_units": false', '"all_units": 1e500'
    )
    assert _code(parse_control_request, overflow_float) == "value_not_json_safe"
    assert _code(parse_control_request, 42) == "invalid_command"


def test_control_request_spec_mapping_is_serializable():
    mapping = CONTROL_OPERATIONS[ControlOperation.UNIT_RESUME].to_mapping()
    assert mapping["operation"] == "runtime.unit.resume"
    assert mapping["action"] == "resume"
    assert mapping["minimum_role"] == "operator"
    assert json.dumps(mapping, sort_keys=True)


def test_control_request_deep_immutability_and_direct_bool_guard():
    source_params = {"nested": ["a", "b"], "pairs": [["k", 1]], "map": {"v": 10}}
    req = ControlRequest(
        operation=ControlOperation.UNIT_START,
        unit_name="alpha",
        parameters=source_params,
        command_id=COMMAND_ID,
        reason="launch",
    )
    source_params["nested"].append("mutated_source")
    view = req.parameters
    view["nested"].append("mutated_view")
    view["pairs"][0].append("mutated_pair")
    exported = req.to_mapping()
    exported["parameters"]["map"]["v"] = 999

    assert req.parameters == {"nested": ["a", "b"], "pairs": [["k", 1]], "map": {"v": 10}}
    assert req.to_mapping()["parameters"] == {
        "nested": ["a", "b"],
        "pairs": [["k", 1]],
        "map": {"v": 10},
    }
    assert json.dumps(req.parameters, sort_keys=True)

    for bad_all_units in (1, 0, "yes", None):
        assert (
            _code(
                ControlRequest,
                ControlOperation.UNIT_START,
                unit_name=None,
                command_id=COMMAND_ID,
                reason="go",
                all_units=bad_all_units,
            )
            == "invalid_parameter"
        )


def test_control_request_equality_preserves_json_types_signed_zero_and_avoids_thaw(monkeypatch):
    import bt_api_run_contracts.control as control_mod

    base = ControlRequest(
        operation=ControlOperation.UNIT_START,
        unit_name="alpha",
        parameters={"flag": True, "count": 1, "zero": 0.0, "nested": [False, 1.0]},
        command_id=COMMAND_ID,
        reason="launch",
    )
    same = ControlRequest(
        operation=ControlOperation.UNIT_START,
        unit_name="alpha",
        parameters={"nested": [False, 1.0], "zero": 0.0, "count": 1, "flag": True},
        command_id=COMMAND_ID,
        reason="launch",
    )
    bool_as_int = ControlRequest(
        operation=ControlOperation.UNIT_START,
        unit_name="alpha",
        parameters={"flag": 1, "count": 1, "zero": 0.0, "nested": [False, 1.0]},
        command_id=COMMAND_ID,
        reason="launch",
    )
    int_as_float = ControlRequest(
        operation=ControlOperation.UNIT_START,
        unit_name="alpha",
        parameters={"flag": True, "count": 1.0, "zero": 0.0, "nested": [False, 1.0]},
        command_id=COMMAND_ID,
        reason="launch",
    )
    neg_zero = ControlRequest(
        operation=ControlOperation.UNIT_START,
        unit_name="alpha",
        parameters={"flag": True, "count": 1, "zero": -0.0, "nested": [False, 1.0]},
        command_id=COMMAND_ID,
        reason="launch",
    )
    nested_false_as_zero = ControlRequest(
        operation=ControlOperation.UNIT_START,
        unit_name="alpha",
        parameters={"flag": True, "count": 1, "zero": 0.0, "nested": [0, 1.0]},
        command_id=COMMAND_ID,
        reason="launch",
    )

    def _forbid_thaw(_value):
        raise AssertionError("ControlRequest.__eq__ must not thaw frozen mappings")

    monkeypatch.setattr(control_mod, "thaw_json_mapping", _forbid_thaw)
    assert base == same
    assert base != bool_as_int
    assert base != int_as_float
    assert base != neg_zero
    assert base != nested_false_as_zero
    assert base != object()
    from bt_api_run_contracts import ControlOperationSpec

    for control_cls in (ControlOperationSpec, ControlRequest):
        with pytest.raises(TypeError):
            type("SubControl", (control_cls,), {})
