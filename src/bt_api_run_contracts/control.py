"""Versioned local control interface: operations, request shape and bounds.

Iteration 66.06 / D66-03 option a.  The transport is loopback HTTP/JSON, but the
operation names, the request DTO and the size bounds live here so a client
(the local CLI, the independent front end, or a later AFI adapter) can depend on
``bt_api_run_contracts`` alone.  This module stays pure data: it imports only the
standard library and sibling contract modules, never a transport or a runtime.

The request is deliberately strict.  Unknown fields, an unknown operation, a
wrong schema, an invented command id, a unit target the operation does not
accept, or a write without a client-supplied ``command_id`` are refused with a
finite code.  Identity never comes from this payload: the operator is resolved
from the credential by the runtime, and the payload cannot name a role.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Tuple

from ._validate import (
    _FrozenJsonDict,
    bounded_text,
    canonical_uuid,
    freeze_json_mapping,
    raise_error,
    thaw_json_mapping,
)
from .errors import RuntimeContractError
from .runtime_config import OperatorRole

CONTROL_REQUEST_SCHEMA = "bt_api_run_contract.control/v1"

#: The only path the loopback server answers.  Everything else is refused so a
#: browser or a rebinding page cannot reach an older, less strict route.
CONTROL_ENDPOINT = "/v1/control"

#: Hard bounds enforced by both the server and the client.
MAX_CONTROL_REQUEST_BYTES = 64 * 1024
MAX_CONTROL_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_CONTROL_PARAMETERS = 32
MAX_CONTROL_REASON_LENGTH = 256
MAX_CONTROL_REASON_BYTES = 512
MAX_CONTROL_CONFIRMATION_LENGTH = 256
MAX_CONTROL_CONFIRMATION_BYTES = 512
MAX_CONTROL_UNIT_NAME_LENGTH = 64


class ControlOperation(str, Enum):
    """The frozen operation names from plan §4.2 (and the CLI-only extras)."""

    UNITS_LIST = "runtime.units.list"
    UNIT_STATUS = "runtime.unit.status"
    UNIT_METADATA = "runtime.unit.metadata"
    UNIT_START = "runtime.unit.start"
    UNIT_STOP = "runtime.unit.stop"
    UNIT_RESTART = "runtime.unit.restart"
    UNIT_PAUSE = "runtime.unit.pause"
    UNIT_RESUME = "runtime.unit.resume"
    UNIT_LOGS = "runtime.unit.logs"
    UNIT_INIT = "runtime.unit.init"
    UNIT_ADOPT = "runtime.unit.adopt"
    UNIT_REGISTER = "runtime.unit.register"
    UNIT_UNREGISTER = "runtime.unit.unregister"
    COMMANDS_GET = "runtime.commands.get"
    COMMANDS_AUDIT = "runtime.commands.audit"
    EVENTS_READ = "runtime.events.read"
    SERVER_INFO = "runtime.server.info"


#: ``unit`` rules: ``required`` (exactly one unit), ``optional`` (all or one),
#: ``forbidden`` (no unit target).
@dataclass(frozen=True, repr=False)
class ControlOperationSpec:
    operation: ControlOperation

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("ControlOperationSpec cannot be subclassed")
    kind: str
    action: Optional[str]
    write: bool
    unit: str
    allows_all_units: bool
    minimum_role: OperatorRole

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "operation": self.operation.value,
            "kind": self.kind,
            "action": self.action,
            "write": self.write,
            "unit": self.unit,
            "allows_all_units": self.allows_all_units,
            "minimum_role": self.minimum_role.value,
        }

    def __repr__(self) -> str:
        return "ControlOperationSpec(operation={!r}, write={!r})".format(
            self.operation.value, self.write
        )


_VIEWER = OperatorRole.VIEWER
_OPERATOR = OperatorRole.OPERATOR
_ADMIN = OperatorRole.ADMIN


def _spec(
    operation: ControlOperation,
    kind: str,
    *,
    action: Optional[str] = None,
    write: bool = False,
    unit: str = "forbidden",
    all_units: bool = False,
    role: OperatorRole = _VIEWER,
) -> ControlOperationSpec:
    return ControlOperationSpec(operation, kind, action, write, unit, all_units, role)


CONTROL_OPERATIONS: Dict[ControlOperation, ControlOperationSpec] = {
    ControlOperation.UNITS_LIST: _spec(ControlOperation.UNITS_LIST, "units_list"),
    ControlOperation.UNIT_STATUS: _spec(
        ControlOperation.UNIT_STATUS, "unit_status", unit="optional"
    ),
    ControlOperation.UNIT_METADATA: _spec(
        ControlOperation.UNIT_METADATA, "unit_metadata", unit="optional"
    ),
    ControlOperation.UNIT_LOGS: _spec(
        ControlOperation.UNIT_LOGS, "unit_logs", unit="required"
    ),
    ControlOperation.UNIT_START: _spec(
        ControlOperation.UNIT_START,
        "unit_action",
        action="start",
        write=True,
        unit="optional",
        all_units=True,
        role=_OPERATOR,
    ),
    ControlOperation.UNIT_STOP: _spec(
        ControlOperation.UNIT_STOP,
        "unit_action",
        action="stop",
        write=True,
        unit="optional",
        all_units=True,
        role=_OPERATOR,
    ),
    ControlOperation.UNIT_RESTART: _spec(
        ControlOperation.UNIT_RESTART,
        "unit_action",
        action="restart",
        write=True,
        unit="required",
        role=_OPERATOR,
    ),
    ControlOperation.UNIT_PAUSE: _spec(
        ControlOperation.UNIT_PAUSE,
        "unit_action",
        action="pause",
        write=True,
        unit="required",
        role=_OPERATOR,
    ),
    ControlOperation.UNIT_RESUME: _spec(
        ControlOperation.UNIT_RESUME,
        "unit_action",
        action="resume",
        write=True,
        unit="required",
        role=_OPERATOR,
    ),
    ControlOperation.UNIT_INIT: _spec(
        ControlOperation.UNIT_INIT,
        "unit_action",
        action="init",
        write=True,
        unit="required",
        role=_ADMIN,
    ),
    ControlOperation.UNIT_ADOPT: _spec(
        ControlOperation.UNIT_ADOPT,
        "unit_action",
        action="adopt",
        write=True,
        unit="required",
        role=_ADMIN,
    ),
    ControlOperation.UNIT_REGISTER: _spec(
        ControlOperation.UNIT_REGISTER,
        "unit_register",
        write=True,
        unit="optional",
        role=_ADMIN,
    ),
    ControlOperation.UNIT_UNREGISTER: _spec(
        ControlOperation.UNIT_UNREGISTER,
        "unit_unregister",
        write=True,
        unit="required",
        role=_ADMIN,
    ),
    ControlOperation.COMMANDS_GET: _spec(ControlOperation.COMMANDS_GET, "commands_get"),
    ControlOperation.COMMANDS_AUDIT: _spec(
        ControlOperation.COMMANDS_AUDIT, "commands_audit", unit="optional"
    ),
    ControlOperation.EVENTS_READ: _spec(
        ControlOperation.EVENTS_READ, "events_read", unit="optional"
    ),
    ControlOperation.SERVER_INFO: _spec(ControlOperation.SERVER_INFO, "server_info"),
}

CONTROL_OPERATION_NAMES = frozenset(item.value for item in ControlOperation)


def control_operation_spec(value: Any) -> Optional[ControlOperationSpec]:
    """Return the spec for an operation name (or enum), else ``None``."""
    if type(value) is ControlOperation:
        return CONTROL_OPERATIONS[value]
    if type(value) is not str:
        return None
    try:
        operation = ControlOperation(value)
    except ValueError:
        return None
    return CONTROL_OPERATIONS[operation]


def is_write_operation(value: Any) -> bool:
    spec = control_operation_spec(value)
    return spec is not None and spec.write


_REQUEST_FIELDS = frozenset(
    {
        "schema",
        "operation",
        "unit",
        "parameters",
        "command_id",
        "reason",
        "confirm",
        "all_units",
    }
)


@dataclass(frozen=True, repr=False)
class ControlRequest:
    """One client request.  It carries no identity and no role."""

    operation: ControlOperation
    unit_name: Optional[str] = None
    parameters: Dict[str, Any] = field(default_factory=dict)
    command_id: Optional[str] = None
    reason: str = ""
    confirm: Optional[str] = None
    all_units: bool = False

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("ControlRequest cannot be subclassed")

    def __getattribute__(self, name: str) -> Any:
        value = object.__getattribute__(self, name)
        if name == "parameters" and type(value) is _FrozenJsonDict:
            return thaw_json_mapping(value)
        return value

    def __post_init__(self) -> None:
        if type(self.operation) is not ControlOperation:
            raise_error("unknown_action")
        spec = CONTROL_OPERATIONS[self.operation]
        object.__setattr__(self, "unit_name", self._unit(spec, self.unit_name))
        if type(self.all_units) is not bool:
            raise_error("invalid_parameter")
        if self.all_units and (not spec.allows_all_units or self.unit_name is not None):
            raise_error("invalid_parameter")
        if spec.kind == "unit_action" and not self.all_units and self.unit_name is None:
            # ``start --all`` and ``stop --all`` require ``all_units=True``;
            # every other lifecycle action must name one registered unit.
            raise_error("invalid_target")
        if spec.write:
            if type(self.reason) is not str or not self.reason.strip():
                raise_error("invalid_reason")
            bounded_text(
                self.reason,
                code="invalid_reason",
                max_length=MAX_CONTROL_REASON_LENGTH,
                max_bytes=MAX_CONTROL_REASON_BYTES,
            )
            if self.command_id is None:
                raise_error("invalid_command_id")
        else:
            bounded_text(
                self.reason,
                code="invalid_reason",
                allow_empty=True,
                max_length=MAX_CONTROL_REASON_LENGTH,
                max_bytes=MAX_CONTROL_REASON_BYTES,
            )
        if self.command_id is not None:
            object.__setattr__(self, "command_id", canonical_uuid(self.command_id))
        if self.confirm is not None:
            object.__setattr__(
                self,
                "confirm",
                bounded_text(
                    self.confirm,
                    code="invalid_parameter",
                    max_length=MAX_CONTROL_CONFIRMATION_LENGTH,
                    max_bytes=MAX_CONTROL_CONFIRMATION_BYTES,
                ),
            )
        object.__setattr__(
            self,
            "parameters",
            freeze_json_mapping(self.parameters, max_items=MAX_CONTROL_PARAMETERS),
        )

    @staticmethod
    def _unit(spec: ControlOperationSpec, value: Any) -> Optional[str]:
        if spec.unit == "forbidden":
            if value is not None:
                raise_error("invalid_target")
            return None
        if value is None:
            if spec.unit == "required":
                raise_error("invalid_target")
            return None
        return bounded_text(
            value,
            code="invalid_target",
            max_length=MAX_CONTROL_UNIT_NAME_LENGTH,
            max_bytes=128,
        )

    @property
    def is_aggregate_target(self) -> bool:
        """Return whether the request targets control-ledger/all-unit scope rather than one unit."""
        return self.unit_name is None

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "schema": CONTROL_REQUEST_SCHEMA,
            "operation": self.operation.value,
            "unit": self.unit_name,
            "parameters": self.parameters,
            "command_id": self.command_id,
            "reason": self.reason,
            "confirm": self.confirm,
            "all_units": self.all_units,
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "ControlRequest":
        if type(raw) is not dict:
            raise_error("invalid_command")
        unknown = set(raw) - _REQUEST_FIELDS
        if unknown:
            raise_error("unknown_field")
        if raw.get("schema") != CONTROL_REQUEST_SCHEMA:
            raise_error("unsupported_schema_version")
        operation = raw.get("operation")
        spec = control_operation_spec(operation)
        if spec is None:
            raise_error("unknown_action")
        all_units = raw.get("all_units", False)
        if type(all_units) is not bool:
            raise_error("invalid_parameter")
        return cls(
            operation=spec.operation,
            unit_name=raw.get("unit"),
            parameters=raw.get("parameters", {}),
            command_id=raw.get("command_id"),
            reason=raw.get("reason", ""),
            confirm=raw.get("confirm"),
            all_units=all_units,
        )

    def __eq__(self, other: object) -> bool:
        if type(other) is not ControlRequest:
            return False
        return (
            self.operation is other.operation
            and self.unit_name == other.unit_name
            and self.command_id == other.command_id
            and self.reason == other.reason
            and self.confirm == other.confirm
            and self.all_units is other.all_units
            and object.__getattribute__(self, "parameters")
            == object.__getattribute__(other, "parameters")
        )

    def __repr__(self) -> str:
        return "ControlRequest(operation={!r}, unit={!r}, command_id={!r})".format(
            self.operation.value, self.unit_name, self.command_id
        )


def _reject_json_constant(value: str) -> None:
    raise_error("value_not_json_safe")


def _parse_finite_json_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise_error("value_not_json_safe")
    return number


def _pairs_without_duplicates(pairs: Tuple[Tuple[str, Any], ...]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if type(key) is not str:
            raise_error("invalid_command")
        if key in result:
            raise_error("duplicate_key")
        result[key] = value
    return result


def parse_control_request(data: Any) -> ControlRequest:
    """Parse one bounded UTF-8 JSON body into a :class:`ControlRequest`."""
    if type(data) is bytes:
        if len(data) > MAX_CONTROL_REQUEST_BYTES:
            raise_error("input_too_large")
        try:
            text = data.decode("utf-8", "strict")
        except UnicodeDecodeError:
            raise_error("invalid_utf8")
    elif type(data) is str:
        if len(data) > MAX_CONTROL_REQUEST_BYTES:
            raise_error("input_too_large")
        try:
            encoded = data.encode("utf-8", "strict")
        except UnicodeEncodeError:
            raise_error("invalid_utf8")
        if len(encoded) > MAX_CONTROL_REQUEST_BYTES:
            raise_error("input_too_large")
        text = data
    else:
        raise_error("invalid_command")
    try:
        raw = json.loads(
            text,
            parse_float=_parse_finite_json_float,
            parse_constant=_reject_json_constant,
            object_pairs_hook=_pairs_without_duplicates,
        )
    except RuntimeContractError:
        raise
    except (ValueError, RecursionError):
        raise_error("invalid_command")
    return ControlRequest.from_mapping(raw)


__all__ = [
    "CONTROL_ENDPOINT",
    "CONTROL_OPERATIONS",
    "CONTROL_OPERATION_NAMES",
    "CONTROL_REQUEST_SCHEMA",
    "MAX_CONTROL_CONFIRMATION_BYTES",
    "MAX_CONTROL_CONFIRMATION_LENGTH",
    "MAX_CONTROL_PARAMETERS",
    "MAX_CONTROL_REASON_BYTES",
    "MAX_CONTROL_REASON_LENGTH",
    "MAX_CONTROL_REQUEST_BYTES",
    "MAX_CONTROL_RESPONSE_BYTES",
    "MAX_CONTROL_UNIT_NAME_LENGTH",
    "ControlOperation",
    "ControlOperationSpec",
    "ControlRequest",
    "control_operation_spec",
    "is_write_operation",
    "parse_control_request",
]
