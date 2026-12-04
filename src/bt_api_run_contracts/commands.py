"""Versioned runtime command and event shapes with finite result codes."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Tuple

from ._validate import (
    MAX_INTEGER,
    _FrozenJsonDict,
    bounded_text,
    canonical_uuid,
    freeze_json_mapping,
    raise_error,
    thaw_json_mapping,
    utc_text,
)
from .errors import RESULT_CODES, RuntimeContractError
from .states import UnitState


class CommandAction(str, Enum):
    START = "start"
    STOP = "stop"
    RESTART = "restart"
    PAUSE = "pause"
    RESUME = "resume"
    LOGS = "logs"
    STATUS = "status"
    REGISTER = "register"
    UNREGISTER = "unregister"
    INIT = "init"
    ADOPT = "adopt"
    AUDIT = "audit"


WRITE_ACTIONS = frozenset(
    {
        CommandAction.START,
        CommandAction.STOP,
        CommandAction.RESTART,
        CommandAction.PAUSE,
        CommandAction.RESUME,
        CommandAction.REGISTER,
        CommandAction.UNREGISTER,
        CommandAction.INIT,
        CommandAction.ADOPT,
    }
)

#: Supervision commands are per-unit except ``stop --all``, ``status`` and
#: ``audit``; aggregate control requests such as ``start --all`` and
#: ``register`` without a unit fan out through the control ledger.
ALL_TARGET_COMMAND_ACTIONS = frozenset(
    {CommandAction.STOP, CommandAction.STATUS, CommandAction.AUDIT}
)
_ALL_TARGET_ACTIONS = ALL_TARGET_COMMAND_ACTIONS
MAX_COMMAND_STEPS = 256


class CommandStatus(str, Enum):
    PENDING = "PENDING"
    CLAIMED = "CLAIMED"
    APPLIED = "APPLIED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"


class ClientType(str, Enum):
    CLI = "cli"
    WEB = "web"
    AFI = "afi"
    INTERNAL = "internal"
    UNKNOWN = "unknown"


def _unit_target(value: Any, action: CommandAction) -> Optional[str]:
    if value is None:
        if action in _ALL_TARGET_ACTIONS:
            return None
        raise_error("invalid_target")
    return bounded_text(value, code="invalid_target", max_length=64, max_bytes=128)


def _result_code(value: Any) -> str:
    if type(value) is not str or value not in RESULT_CODES:
        raise_error("unknown_result_code")
    return value


def _optional_result_code(value: Any) -> Optional[str]:
    if value is None:
        return None
    return _result_code(value)


@dataclass(frozen=True, repr=False)
class RuntimeCommand:
    command_id: str
    action: CommandAction
    unit_name: Optional[str]
    reason: str
    actor: str
    client: ClientType
    requested_at_utc: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    status: Optional[CommandStatus] = None

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("RuntimeCommand cannot be subclassed")

    def __getattribute__(self, name: str) -> Any:
        value = object.__getattribute__(self, name)
        if name == "parameters" and type(value) is _FrozenJsonDict:
            return thaw_json_mapping(value)
        return value

    def __post_init__(self) -> None:
        object.__setattr__(self, "command_id", canonical_uuid(self.command_id))
        if type(self.action) is not CommandAction:
            raise_error("unknown_action")
        object.__setattr__(self, "unit_name", _unit_target(self.unit_name, self.action))
        if type(self.actor) is not str:
            raise_error("invalid_actor")
        bounded_text(self.actor, code="invalid_actor", max_length=128, max_bytes=256)
        if type(self.client) is not ClientType:
            raise_error("invalid_type")
        utc_text(self.requested_at_utc)
        if self.action in WRITE_ACTIONS:
            if type(self.reason) is not str or not self.reason.strip():
                raise_error("invalid_reason")
            bounded_text(self.reason, code="invalid_reason", max_length=256, max_bytes=512)
        else:
            bounded_text(self.reason, code="invalid_reason", allow_empty=True)
        object.__setattr__(self, "parameters", freeze_json_mapping(self.parameters))
        if self.status is not None and type(self.status) is not CommandStatus:
            raise_error("invalid_command")

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "command_id": self.command_id,
            "action": self.action.value,
            "unit_name": self.unit_name,
            "reason": self.reason,
            "actor": self.actor,
            "client": self.client.value,
            "requested_at_utc": self.requested_at_utc,
            "parameters": self.parameters,
            "status": None if self.status is None else self.status.value,
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "RuntimeCommand":
        if type(raw) is not dict:
            raise_error("invalid_command")
        fields = {
            "command_id",
            "action",
            "unit_name",
            "reason",
            "actor",
            "client",
            "requested_at_utc",
            "parameters",
            "status",
        }
        if set(raw) != fields:
            raise_error("unknown_field")
        try:
            action = CommandAction(raw["action"])
            client = ClientType(raw["client"])
            status = None if raw["status"] is None else CommandStatus(raw["status"])
        except (ValueError, TypeError):
            raise_error("invalid_command")
        return cls(
            command_id=raw["command_id"],
            action=action,
            unit_name=raw["unit_name"],
            reason=raw["reason"],
            actor=raw["actor"],
            client=client,
            requested_at_utc=raw["requested_at_utc"],
            parameters=raw["parameters"],
            status=status,
        )

    def __eq__(self, other: object) -> bool:
        if type(other) is not RuntimeCommand:
            return False
        return (
            self.command_id == other.command_id
            and self.action is other.action
            and self.unit_name == other.unit_name
            and self.reason == other.reason
            and self.actor == other.actor
            and self.client is other.client
            and self.requested_at_utc == other.requested_at_utc
            and self.status is other.status
            and object.__getattribute__(self, "parameters")
            == object.__getattribute__(other, "parameters")
        )

    def __repr__(self) -> str:
        return "RuntimeCommand(command_id={!r}, action={!r}, unit_name={!r})".format(
            self.command_id, self.action.value, self.unit_name
        )


@dataclass(frozen=True, repr=False)
class CommandStep:
    name: str
    code: str
    at_utc: str
    detail: Dict[str, Any] = field(default_factory=dict)

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("CommandStep cannot be subclassed")

    def __getattribute__(self, name: str) -> Any:
        value = object.__getattribute__(self, name)
        if name == "detail" and type(value) is _FrozenJsonDict:
            return thaw_json_mapping(value)
        return value

    def __post_init__(self) -> None:
        bounded_text(self.name, code="invalid_type", max_length=64, max_bytes=128)
        _result_code(self.code)
        utc_text(self.at_utc)
        object.__setattr__(self, "detail", freeze_json_mapping(self.detail))

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "code": self.code,
            "at_utc": self.at_utc,
            "detail": self.detail,
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "CommandStep":
        if type(raw) is not dict or set(raw) != {"name", "code", "at_utc", "detail"}:
            raise_error("invalid_type")
        return cls(
            name=raw["name"],
            code=raw["code"],
            at_utc=raw["at_utc"],
            detail=raw["detail"],
        )

    def __eq__(self, other: object) -> bool:
        if type(other) is not CommandStep:
            return False
        return (
            self.name == other.name
            and self.code == other.code
            and self.at_utc == other.at_utc
            and object.__getattribute__(self, "detail")
            == object.__getattribute__(other, "detail")
        )

    def __repr__(self) -> str:
        return "CommandStep(name={!r}, code={!r})".format(self.name, self.code)


@dataclass(frozen=True, repr=False)
class CommandOutcome:
    command_id: str
    action: CommandAction
    unit_name: Optional[str]
    status: CommandStatus
    code: str
    state: UnitState
    detail: Dict[str, Any] = field(default_factory=dict)
    steps: Tuple[CommandStep, ...] = ()

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("CommandOutcome cannot be subclassed")

    def __getattribute__(self, name: str) -> Any:
        value = object.__getattribute__(self, name)
        if name == "detail" and type(value) is _FrozenJsonDict:
            return thaw_json_mapping(value)
        return value

    def __post_init__(self) -> None:
        object.__setattr__(self, "command_id", canonical_uuid(self.command_id))
        if type(self.action) is not CommandAction:
            raise_error("unknown_action")
        object.__setattr__(self, "unit_name", _unit_target(self.unit_name, self.action))
        if type(self.status) is not CommandStatus:
            raise_error("invalid_command")
        _result_code(self.code)
        if type(self.state) is not UnitState:
            raise_error("invalid_state")
        object.__setattr__(self, "detail", freeze_json_mapping(self.detail))
        if type(self.steps) not in (tuple, list):
            raise_error("invalid_type")
        if len(self.steps) > MAX_COMMAND_STEPS:
            raise_error("invalid_command")
        steps = tuple(self.steps)
        for step in steps:
            if type(step) is not CommandStep:
                raise_error("invalid_type")
        object.__setattr__(self, "steps", steps)

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "command_id": self.command_id,
            "action": self.action.value,
            "unit_name": self.unit_name,
            "status": self.status.value,
            "code": self.code,
            "state": self.state.value,
            "detail": self.detail,
            "steps": [step.to_mapping() for step in self.steps],
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "CommandOutcome":
        if type(raw) is not dict:
            raise_error("invalid_command")
        fields = {
            "command_id",
            "action",
            "unit_name",
            "status",
            "code",
            "state",
            "detail",
            "steps",
        }
        if set(raw) != fields:
            raise_error("unknown_field")
        try:
            action = CommandAction(raw["action"])
            status = CommandStatus(raw["status"])
            state = UnitState(raw["state"])
        except (ValueError, TypeError):
            raise_error("invalid_command")
        steps = raw["steps"]
        if type(steps) is not list or len(steps) > MAX_COMMAND_STEPS:
            raise_error("invalid_command")
        return cls(
            command_id=raw["command_id"],
            action=action,
            unit_name=raw["unit_name"],
            status=status,
            code=raw["code"],
            state=state,
            detail=raw["detail"],
            steps=tuple(CommandStep.from_mapping(step) for step in steps),
        )

    def __eq__(self, other: object) -> bool:
        if type(other) is not CommandOutcome:
            return False
        return (
            self.command_id == other.command_id
            and self.action is other.action
            and self.unit_name == other.unit_name
            and self.status is other.status
            and self.code == other.code
            and self.state is other.state
            and self.steps == other.steps
            and object.__getattribute__(self, "detail")
            == object.__getattribute__(other, "detail")
        )

    def __repr__(self) -> str:
        return "CommandOutcome(command_id={!r}, action={!r}, status={!r}, code={!r})".format(
            self.command_id, self.action.value, self.status.value, self.code
        )


class EventKind(str, Enum):
    UNIT_STATE_CHANGED = "unit_state_changed"
    COMMAND_ACCEPTED = "command_accepted"
    COMMAND_RESULT = "command_result"
    ESCALATION_STEP = "escalation_step"
    HEARTBEAT_STALE = "heartbeat_stale"
    TAKEOVER = "takeover"
    TAKEOVER_REFUSED = "takeover_refused"
    STOP_STEP = "stop_step"
    PROCESS_EXIT = "process_exit"


@dataclass(frozen=True, repr=False)
class RuntimeEvent:
    sequence: int
    kind: EventKind
    unit_name: Optional[str]
    command_id: Optional[str]
    at_utc: str
    code: Optional[str]
    detail: Dict[str, Any] = field(default_factory=dict)

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("RuntimeEvent cannot be subclassed")

    def __getattribute__(self, name: str) -> Any:
        value = object.__getattribute__(self, name)
        if name == "detail" and type(value) is _FrozenJsonDict:
            return thaw_json_mapping(value)
        return value

    def __post_init__(self) -> None:
        if type(self.sequence) is not int or self.sequence < 0 or self.sequence > MAX_INTEGER:
            raise_error("invalid_event")
        if type(self.kind) is not EventKind:
            raise_error("invalid_event")
        if self.unit_name is not None:
            try:
                bounded_text(self.unit_name, code="invalid_event", max_length=64, max_bytes=128)
            except RuntimeContractError:
                raise_error("invalid_event")
        if self.command_id is not None:
            try:
                object.__setattr__(self, "command_id", canonical_uuid(self.command_id))
            except RuntimeContractError:
                raise_error("invalid_event")
        try:
            utc_text(self.at_utc, code="invalid_event")
        except RuntimeContractError:
            raise_error("invalid_event")
        _optional_result_code(self.code)
        object.__setattr__(
            self, "detail", freeze_json_mapping(self.detail, code="invalid_event")
        )

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "sequence": self.sequence,
            "kind": self.kind.value,
            "unit_name": self.unit_name,
            "command_id": self.command_id,
            "at_utc": self.at_utc,
            "code": self.code,
            "detail": self.detail,
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "RuntimeEvent":
        if type(raw) is not dict:
            raise_error("invalid_event")
        fields = {"sequence", "kind", "unit_name", "command_id", "at_utc", "code", "detail"}
        if set(raw) != fields:
            raise_error("invalid_event")
        try:
            kind = EventKind(raw["kind"])
        except (ValueError, TypeError):
            raise_error("invalid_event")
        return cls(
            sequence=raw["sequence"],
            kind=kind,
            unit_name=raw["unit_name"],
            command_id=raw["command_id"],
            at_utc=raw["at_utc"],
            code=raw["code"],
            detail=raw["detail"],
        )

    def __eq__(self, other: object) -> bool:
        if type(other) is not RuntimeEvent:
            return False
        return (
            self.sequence == other.sequence
            and self.kind is other.kind
            and self.unit_name == other.unit_name
            and self.command_id == other.command_id
            and self.at_utc == other.at_utc
            and self.code == other.code
            and object.__getattribute__(self, "detail")
            == object.__getattribute__(other, "detail")
        )

    def __repr__(self) -> str:
        return "RuntimeEvent(sequence={!r}, kind={!r})".format(
            self.sequence, self.kind.value
        )
