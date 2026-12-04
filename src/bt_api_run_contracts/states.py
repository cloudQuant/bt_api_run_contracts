"""Versioned unit state vocabulary, final summary and fail-closed mapping.

The state machine is a vocabulary plus an allowed-transition table.  It grants
no authority: ``RUNNING`` does not prove reconciliation, account completeness
or trading readiness, and a clean ``STOPPED`` is only derived from a summary
whose strategy UUID, run identifier and process identity all match.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional, Tuple

from ._validate import (
    bounded_text,
    canonical_uuid,
    raise_error,
    utc_text,
)
from .errors import RuntimeContractError


SUMMARY_SCHEMA = "bt_api_run_summary/v1"


class UnitKind(str, Enum):
    STRATEGY = "strategy"


class AccessMode(str, Enum):
    DIRECT = "direct"
    GATEWAY = "gateway"


class IdentityState(str, Enum):
    PRESENT = "present"
    NOT_INITIALIZED = "not_initialized"
    MISMATCH = "mismatch"
    CORRUPT = "corrupt"
    UNKNOWN = "unknown"


class UnitState(str, Enum):
    NOT_INITIALIZED = "NOT_INITIALIZED"
    INITIALIZED_NO_RUN = "INITIALIZED_NO_RUN"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    STALE = "STALE"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    STOPPED_WITH_WORKING_ORDERS = "STOPPED_WITH_WORKING_ORDERS"
    STOPPED_WITH_WRITE_IN_FLIGHT = "STOPPED_WITH_WRITE_IN_FLIGHT"
    BLOCKED = "BLOCKED"
    CRASHED = "CRASHED"
    KILLED = "KILLED"
    LOST = "LOST"
    UNMANAGED_RUNNING = "UNMANAGED_RUNNING"
    UNKNOWN = "UNKNOWN"


TERMINAL_UNIT_STATES = frozenset(
    {
        UnitState.STOPPED,
        UnitState.STOPPED_WITH_WORKING_ORDERS,
        UnitState.STOPPED_WITH_WRITE_IN_FLIGHT,
        UnitState.BLOCKED,
        UnitState.CRASHED,
        UnitState.KILLED,
        UnitState.LOST,
    }
)

_ALLOWED_TRANSITIONS: Dict[UnitState, frozenset] = {
    UnitState.NOT_INITIALIZED: frozenset(
        {UnitState.NOT_INITIALIZED, UnitState.STARTING, UnitState.UNKNOWN}
    ),
    UnitState.INITIALIZED_NO_RUN: frozenset(
        {
            UnitState.INITIALIZED_NO_RUN,
            UnitState.STARTING,
            UnitState.UNMANAGED_RUNNING,
            UnitState.NOT_INITIALIZED,
            UnitState.UNKNOWN,
        }
    ),
    UnitState.STARTING: frozenset(
        {
            UnitState.STARTING,
            UnitState.RUNNING,
            UnitState.STALE,
            UnitState.STOPPING,
            UnitState.BLOCKED,
            UnitState.CRASHED,
            UnitState.KILLED,
            UnitState.LOST,
            UnitState.UNKNOWN,
        }
    ),
    UnitState.RUNNING: frozenset(
        {
            UnitState.RUNNING,
            UnitState.STALE,
            UnitState.STOPPING,
            UnitState.CRASHED,
            UnitState.KILLED,
            UnitState.LOST,
            UnitState.UNKNOWN,
        }
    ),
    UnitState.STALE: frozenset(
        {
            UnitState.STALE,
            UnitState.RUNNING,
            UnitState.STOPPING,
            UnitState.CRASHED,
            UnitState.KILLED,
            UnitState.LOST,
            UnitState.UNKNOWN,
        }
    ),
    UnitState.STOPPING: frozenset(
        {
            UnitState.STOPPING,
            UnitState.STOPPED,
            UnitState.STOPPED_WITH_WORKING_ORDERS,
            UnitState.STOPPED_WITH_WRITE_IN_FLIGHT,
            UnitState.BLOCKED,
            UnitState.CRASHED,
            UnitState.KILLED,
            UnitState.LOST,
            UnitState.UNKNOWN,
        }
    ),
    UnitState.STOPPED: frozenset(
        {UnitState.STOPPED, UnitState.STARTING, UnitState.INITIALIZED_NO_RUN, UnitState.UNKNOWN}
    ),
    UnitState.STOPPED_WITH_WORKING_ORDERS: frozenset(
        {
            UnitState.STOPPED_WITH_WORKING_ORDERS,
            UnitState.STARTING,
            UnitState.INITIALIZED_NO_RUN,
            UnitState.UNKNOWN,
        }
    ),
    UnitState.STOPPED_WITH_WRITE_IN_FLIGHT: frozenset(
        {
            UnitState.STOPPED_WITH_WRITE_IN_FLIGHT,
            UnitState.STARTING,
            UnitState.INITIALIZED_NO_RUN,
            UnitState.UNKNOWN,
        }
    ),
    UnitState.BLOCKED: frozenset(
        {UnitState.BLOCKED, UnitState.STARTING, UnitState.INITIALIZED_NO_RUN, UnitState.UNKNOWN}
    ),
    UnitState.CRASHED: frozenset(
        {UnitState.CRASHED, UnitState.STARTING, UnitState.INITIALIZED_NO_RUN, UnitState.UNKNOWN}
    ),
    UnitState.KILLED: frozenset(
        {UnitState.KILLED, UnitState.STARTING, UnitState.INITIALIZED_NO_RUN, UnitState.UNKNOWN}
    ),
    UnitState.LOST: frozenset(
        {UnitState.LOST, UnitState.STARTING, UnitState.INITIALIZED_NO_RUN, UnitState.UNKNOWN}
    ),
    UnitState.UNMANAGED_RUNNING: frozenset(
        {UnitState.UNMANAGED_RUNNING, UnitState.RUNNING, UnitState.UNKNOWN}
    ),
    UnitState.UNKNOWN: frozenset(UnitState),
}


def transition_allowed(current: UnitState, target: UnitState) -> bool:
    if type(current) is not UnitState or type(target) is not UnitState:
        raise_error("invalid_state_transition")
    return target in _ALLOWED_TRANSITIONS[current]


class ProcessOutcome(str, Enum):
    EXITED = "exited"
    CRASHED = "crashed"
    KILLED = "killed"
    LOST = "lost"
    UNKNOWN = "unknown"


class SummaryOutcome(str, Enum):
    STOPPED = "STOPPED"
    STOPPED_WITH_WORKING_ORDERS = "STOPPED_WITH_WORKING_ORDERS"
    STOPPED_WITH_WRITE_IN_FLIGHT = "STOPPED_WITH_WRITE_IN_FLIGHT"
    BLOCKED = "BLOCKED"
    CRASHED = "CRASHED"
    KILLED = "KILLED"
    UNKNOWN = "UNKNOWN"


class StopSource(str, Enum):
    SIGTERM = "SIGTERM"
    SIGBREAK = "SIGBREAK"
    STOP_FILE = "stop_file"
    INTERNAL = "internal"
    UNKNOWN = "UNKNOWN"


def _summary_text(value: Any, *, max_length: int, max_bytes: int) -> str:
    try:
        return bounded_text(
            value, code="invalid_summary", max_length=max_length, max_bytes=max_bytes
        )
    except RuntimeContractError:
        raise_error("invalid_summary")


_STOP_SUMMARY_OUTCOMES = frozenset(
    {
        SummaryOutcome.STOPPED,
        SummaryOutcome.STOPPED_WITH_WORKING_ORDERS,
        SummaryOutcome.STOPPED_WITH_WRITE_IN_FLIGHT,
    }
)


@dataclass(frozen=True, repr=False)
class ProcessIdentityRef:
    pid: int
    create_time: str
    boot_id: str
    command_digest: str

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("ProcessIdentityRef cannot be subclassed")

    def __post_init__(self) -> None:
        if type(self.pid) is not int or self.pid <= 0 or self.pid > 2 ** 31:
            raise_error("invalid_summary")
        _summary_text(self.create_time, max_length=128, max_bytes=256)
        _summary_text(self.boot_id, max_length=128, max_bytes=256)
        _summary_text(self.command_digest, max_length=128, max_bytes=256)

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "pid": self.pid,
            "create_time": self.create_time,
            "boot_id": self.boot_id,
            "command_digest": self.command_digest,
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "ProcessIdentityRef":
        if type(raw) is not dict:
            raise_error("invalid_summary")
        fields = {"pid", "create_time", "boot_id", "command_digest"}
        if set(raw) != fields:
            raise_error("invalid_summary")
        return cls(
            pid=raw["pid"],
            create_time=raw["create_time"],
            boot_id=raw["boot_id"],
            command_digest=raw["command_digest"],
        )


@dataclass(frozen=True, repr=False)
class FinalSummary:
    """Candidate BT final-summary shape (66.02 must reconcile field spelling).

    Only a summary whose schema, strategy UUID, run identifier and process
    identity all match the current run can prove a terminal stop conclusion.
    """

    schema: str
    strategy_uuid: str
    run_id: str
    process: ProcessIdentityRef
    outcome: SummaryOutcome
    stop_source: StopSource
    stop_requested_at_utc: Optional[str]
    working_orders_unresolved: bool
    write_in_flight_unresolved: bool
    unknown_unresolved: bool
    startup_rejected: bool
    rejection_code: Optional[str]

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("FinalSummary cannot be subclassed")

    def __post_init__(self) -> None:
        if type(self.schema) is not str or self.schema != SUMMARY_SCHEMA:
            raise_error("invalid_summary")
        try:
            canonical_uuid(self.strategy_uuid, require_v4=True)
            canonical_uuid(self.run_id)
        except RuntimeContractError:
            raise_error("invalid_summary")
        except Exception:
            raise_error("invalid_summary")
        if type(self.process) is not ProcessIdentityRef:
            raise_error("invalid_summary")
        if type(self.outcome) is not SummaryOutcome:
            raise_error("invalid_summary")
        if type(self.stop_source) is not StopSource:
            raise_error("invalid_summary")
        if self.stop_requested_at_utc is not None:
            try:
                utc_text(self.stop_requested_at_utc, code="invalid_summary")
            except RuntimeContractError:
                raise_error("invalid_summary")
        for name in (
            "working_orders_unresolved",
            "write_in_flight_unresolved",
            "unknown_unresolved",
            "startup_rejected",
        ):
            if type(getattr(self, name)) is not bool:
                raise_error("invalid_summary")
        if self.startup_rejected:
            if self.rejection_code is None:
                raise_error("invalid_summary")
            _summary_text(self.rejection_code, max_length=64, max_bytes=128)
        elif self.rejection_code is not None:
            _summary_text(self.rejection_code, max_length=64, max_bytes=128)

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "schema": self.schema,
            "strategy_uuid": self.strategy_uuid,
            "run_id": self.run_id,
            "process": self.process.to_mapping(),
            "outcome": self.outcome.value,
            "stop_source": self.stop_source.value,
            "stop_requested_at_utc": self.stop_requested_at_utc,
            "working_orders_unresolved": self.working_orders_unresolved,
            "write_in_flight_unresolved": self.write_in_flight_unresolved,
            "unknown_unresolved": self.unknown_unresolved,
            "startup_rejected": self.startup_rejected,
            "rejection_code": self.rejection_code,
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "FinalSummary":
        if type(raw) is not dict:
            raise_error("invalid_summary")
        fields = {
            "schema",
            "strategy_uuid",
            "run_id",
            "process",
            "outcome",
            "stop_source",
            "stop_requested_at_utc",
            "working_orders_unresolved",
            "write_in_flight_unresolved",
            "unknown_unresolved",
            "startup_rejected",
            "rejection_code",
        }
        if set(raw) != fields:
            raise_error("invalid_summary")
        try:
            outcome = SummaryOutcome(raw["outcome"])
            stop_source = StopSource(raw["stop_source"])
        except (ValueError, TypeError):
            raise_error("invalid_summary")
        return cls(
            schema=raw["schema"],
            strategy_uuid=raw["strategy_uuid"],
            run_id=raw["run_id"],
            process=ProcessIdentityRef.from_mapping(raw["process"]),
            outcome=outcome,
            stop_source=stop_source,
            stop_requested_at_utc=raw["stop_requested_at_utc"],
            working_orders_unresolved=raw["working_orders_unresolved"],
            write_in_flight_unresolved=raw["write_in_flight_unresolved"],
            unknown_unresolved=raw["unknown_unresolved"],
            startup_rejected=raw["startup_rejected"],
            rejection_code=raw["rejection_code"],
        )

    def __repr__(self) -> str:
        return "FinalSummary(outcome={!r}, strategy_uuid={!r}, run_id={!r})".format(
            self.outcome.value, self.strategy_uuid, self.run_id
        )


@dataclass(frozen=True, repr=False)
class StopConclusion:
    state: UnitState
    clean: bool
    pending_fields: Tuple[str, ...]
    outcome: SummaryOutcome

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("StopConclusion cannot be subclassed")

    def __post_init__(self) -> None:
        if type(self.state) is not UnitState or type(self.outcome) is not SummaryOutcome:
            raise_error("invalid_summary")
        if type(self.clean) is not bool:
            raise_error("invalid_summary")
        if type(self.pending_fields) is not tuple:
            raise_error("invalid_summary")
        for item in self.pending_fields:
            _summary_text(item, max_length=64, max_bytes=128)
        if self.clean and (self.state is not UnitState.STOPPED or self.pending_fields):
            raise_error("invalid_summary")
        if not self.clean and self.state is UnitState.STOPPED:
            raise_error("invalid_summary")


def _same_canonical_uuid(summary_value: str, expected_value: str) -> bool:
    try:
        return canonical_uuid(summary_value) == canonical_uuid(expected_value)
    except RuntimeContractError:
        return False


def validate_final_summary(
    summary: Any,
    *,
    strategy_uuid: str,
    run_id: str,
    process: ProcessIdentityRef,
) -> FinalSummary:
    if type(summary) is not FinalSummary:
        raise_error("invalid_summary")
    if type(process) is not ProcessIdentityRef:
        raise_error("invalid_summary")
    if type(strategy_uuid) is not str or type(run_id) is not str:
        raise_error("invalid_summary")
    if (
        not _same_canonical_uuid(summary.strategy_uuid, strategy_uuid)
        or not _same_canonical_uuid(summary.run_id, run_id)
        or summary.process != process
    ):
        raise_error("summary_identity_mismatch")
    return summary


def _stop_pending_fields(summary: FinalSummary) -> Tuple[str, ...]:
    pending = []
    if summary.working_orders_unresolved or (
        summary.outcome is SummaryOutcome.STOPPED_WITH_WORKING_ORDERS
    ):
        pending.append("working_orders")
    if summary.write_in_flight_unresolved or (
        summary.outcome is SummaryOutcome.STOPPED_WITH_WRITE_IN_FLIGHT
    ):
        pending.append("write_in_flight")
    if summary.unknown_unresolved:
        pending.append("unknown")
    return tuple(pending)


def summarize_stop_state(summary: FinalSummary) -> UnitState:
    if type(summary) is not FinalSummary:
        raise_error("invalid_summary")
    outcome = summary.outcome
    if outcome is SummaryOutcome.BLOCKED:
        if summary.startup_rejected and summary.rejection_code:
            return UnitState.BLOCKED
        return UnitState.UNKNOWN
    if outcome is SummaryOutcome.CRASHED:
        return UnitState.CRASHED
    if outcome is SummaryOutcome.KILLED:
        return UnitState.KILLED
    if outcome in _STOP_SUMMARY_OUTCOMES:
        pending = _stop_pending_fields(summary)
        if "write_in_flight" in pending:
            return UnitState.STOPPED_WITH_WRITE_IN_FLIGHT
        if "working_orders" in pending:
            return UnitState.STOPPED_WITH_WORKING_ORDERS
        if "unknown" in pending:
            return UnitState.UNKNOWN
        return UnitState.STOPPED
    return UnitState.UNKNOWN


def derive_stop_conclusion(
    summary: FinalSummary,
    *,
    strategy_uuid: str,
    run_id: str,
    process: ProcessIdentityRef,
) -> StopConclusion:
    validate_final_summary(
        summary, strategy_uuid=strategy_uuid, run_id=run_id, process=process
    )
    pending = _stop_pending_fields(summary)
    state = summarize_stop_state(summary)
    clean = state is UnitState.STOPPED and not pending
    return StopConclusion(
        state=state,
        clean=clean,
        pending_fields=pending,
        outcome=summary.outcome,
    )


def classify_unit_state(
    identity_state: IdentityState,
    *,
    has_history_record: bool,
    summary_state: Optional[UnitState] = None,
    process_outcome: Optional[ProcessOutcome] = None,
    observed_running: bool = False,
) -> UnitState:
    """Derive the runtime-view state without inventing a clean history.

    An empty or missing summary with an existing history record is UNKNOWN, not
    ``INITIALIZED_NO_RUN`` and not ``STOPPED``.
    """
    if type(identity_state) is not IdentityState:
        raise_error("invalid_state_transition")
    if type(has_history_record) is not bool or type(observed_running) is not bool:
        raise_error("invalid_state_transition")
    if summary_state is not None and (
        type(summary_state) is not UnitState
        or (
            summary_state not in TERMINAL_UNIT_STATES
            and summary_state is not UnitState.UNKNOWN
        )
    ):
        raise_error("invalid_state_transition")
    if process_outcome is not None and type(process_outcome) is not ProcessOutcome:
        raise_error("invalid_state_transition")

    if identity_state is IdentityState.NOT_INITIALIZED:
        return UnitState.NOT_INITIALIZED
    if identity_state is not IdentityState.PRESENT:
        return UnitState.UNKNOWN
    if observed_running:
        if not has_history_record and summary_state is None:
            return UnitState.UNMANAGED_RUNNING
        return UnitState.UNKNOWN
    if summary_state is not None:
        return summary_state
    if not has_history_record:
        return UnitState.INITIALIZED_NO_RUN
    if process_outcome is ProcessOutcome.CRASHED:
        return UnitState.CRASHED
    if process_outcome is ProcessOutcome.KILLED:
        return UnitState.KILLED
    if process_outcome in (ProcessOutcome.LOST, ProcessOutcome.EXITED):
        return UnitState.LOST
    return UnitState.UNKNOWN
