"""Versioned unit state machine, process outcome and final-summary contract."""

from __future__ import annotations

import dataclasses
import uuid

import pytest

from bt_api_run_contracts import (
    FinalSummary,
    IdentityState,
    ProcessIdentityRef,
    ProcessOutcome,
    RuntimeContractError,
    StopSource,
    SummaryOutcome,
    UnitState,
    classify_unit_state,
    derive_stop_conclusion,
    summarize_stop_state,
    transition_allowed,
    validate_final_summary,
)


def _identity(pid=4242):
    return ProcessIdentityRef(
        pid=pid,
        create_time="linux:99123",
        boot_id="boot-1",
        command_digest="sha256:abc",
    )


def _summary(**overrides):
    values = dict(
        schema="bt_api_run_summary/v1",
        strategy_uuid=str(uuid.uuid4()),
        run_id=str(uuid.uuid4()),
        process=_identity(),
        outcome=SummaryOutcome.STOPPED,
        stop_source=StopSource.SIGTERM,
        stop_requested_at_utc="2026-11-15T10:00:00+00:00",
        working_orders_unresolved=False,
        write_in_flight_unresolved=False,
        unknown_unresolved=False,
        startup_rejected=False,
        rejection_code=None,
    )
    values.update(overrides)
    return FinalSummary(**values)


def test_every_documented_state_is_vocabulary_not_a_permission():
    expected = {
        "NOT_INITIALIZED",
        "INITIALIZED_NO_RUN",
        "STARTING",
        "RUNNING",
        "STALE",
        "STOPPING",
        "STOPPED",
        "STOPPED_WITH_WORKING_ORDERS",
        "STOPPED_WITH_WRITE_IN_FLIGHT",
        "BLOCKED",
        "CRASHED",
        "KILLED",
        "LOST",
        "UNMANAGED_RUNNING",
        "UNKNOWN",
    }
    assert {state.value for state in UnitState} == expected


def test_state_transitions_are_closed_and_unknown_is_always_reachable():
    assert transition_allowed(UnitState.INITIALIZED_NO_RUN, UnitState.STARTING)
    assert transition_allowed(UnitState.STARTING, UnitState.RUNNING)
    assert transition_allowed(UnitState.RUNNING, UnitState.STALE)
    assert transition_allowed(UnitState.STALE, UnitState.RUNNING)
    assert transition_allowed(UnitState.RUNNING, UnitState.STOPPING)
    assert transition_allowed(UnitState.STOPPING, UnitState.STOPPED_WITH_WORKING_ORDERS)
    assert transition_allowed(UnitState.STOPPED, UnitState.STARTING)
    assert transition_allowed(UnitState.BLOCKED, UnitState.STARTING)
    assert transition_allowed(UnitState.UNMANAGED_RUNNING, UnitState.UNKNOWN)
    assert transition_allowed(UnitState.LOST, UnitState.UNKNOWN)
    for state in UnitState:
        assert transition_allowed(state, UnitState.UNKNOWN)

    assert not transition_allowed(UnitState.INITIALIZED_NO_RUN, UnitState.STOPPED)
    assert not transition_allowed(UnitState.STOPPING, UnitState.RUNNING)
    assert not transition_allowed(UnitState.NOT_INITIALIZED, UnitState.RUNNING)
    assert not transition_allowed(UnitState.STOPPED, UnitState.STOPPED_WITH_WRITE_IN_FLIGHT)
    with pytest.raises(RuntimeContractError) as caught:
        transition_allowed(UnitState.RUNNING, "RUNNING")  # type: ignore[arg-type]
    assert caught.value.code == "invalid_state_transition"


def test_empty_history_is_unknown_not_a_clean_stop():
    assert (
        classify_unit_state(IdentityState.PRESENT, has_history_record=False)
        is UnitState.INITIALIZED_NO_RUN
    )
    assert (
        classify_unit_state(IdentityState.PRESENT, has_history_record=True)
        is UnitState.UNKNOWN
    )
    assert (
        classify_unit_state(IdentityState.PRESENT, has_history_record=True, summary_state=None)
        is UnitState.UNKNOWN
    )
    assert (
        classify_unit_state(
            IdentityState.PRESENT,
            has_history_record=True,
            summary_state=UnitState.STOPPED,
        )
        is UnitState.STOPPED
    )
    assert (
        classify_unit_state(IdentityState.PRESENT, has_history_record=False, summary_state=UnitState.STOPPED)
        is UnitState.STOPPED
    )


@pytest.mark.parametrize(
    "identity_state, expected",
    (
        (IdentityState.NOT_INITIALIZED, UnitState.NOT_INITIALIZED),
        (IdentityState.MISMATCH, UnitState.UNKNOWN),
        (IdentityState.CORRUPT, UnitState.UNKNOWN),
        (IdentityState.UNKNOWN, UnitState.UNKNOWN),
    ),
)
def test_identity_observation_maps_fail_closed(identity_state, expected):
    assert classify_unit_state(identity_state, has_history_record=False) is expected


def test_missing_summary_reports_a_process_outcome_and_never_clean_stop():
    assert (
        classify_unit_state(
            IdentityState.PRESENT,
            has_history_record=True,
            process_outcome=ProcessOutcome.CRASHED,
        )
        is UnitState.CRASHED
    )
    assert (
        classify_unit_state(
            IdentityState.PRESENT,
            has_history_record=True,
            process_outcome=ProcessOutcome.KILLED,
        )
        is UnitState.KILLED
    )
    assert (
        classify_unit_state(
            IdentityState.PRESENT,
            has_history_record=True,
            process_outcome=ProcessOutcome.LOST,
        )
        is UnitState.LOST
    )
    assert (
        classify_unit_state(
            IdentityState.PRESENT,
            has_history_record=True,
            process_outcome=ProcessOutcome.UNKNOWN,
        )
        is UnitState.UNKNOWN
    )


def test_summary_requires_matching_strategy_run_and_process_identity():
    summary = _summary()
    validate_final_summary(
        summary,
        strategy_uuid=summary.strategy_uuid,
        run_id=summary.run_id,
        process=summary.process,
    )
    for override in (
        {"strategy_uuid": str(uuid.uuid4())},
        {"run_id": str(uuid.uuid4())},
        {"process": _identity(pid=9999)},
    ):
        bad = dataclasses.replace(summary, **override)
        with pytest.raises(RuntimeContractError) as caught:
            validate_final_summary(
                bad,
                strategy_uuid=summary.strategy_uuid,
                run_id=summary.run_id,
                process=summary.process,
            )
        assert caught.value.code == "summary_identity_mismatch"


def test_summary_rejects_empty_or_non_uuid_identity_values():
    with pytest.raises(RuntimeContractError) as caught:
        _summary(strategy_uuid="")
    assert caught.value.code == "invalid_summary"
    with pytest.raises(RuntimeContractError) as caught:
        _summary(run_id="not-a-uuid")
    assert caught.value.code == "invalid_summary"
    with pytest.raises(RuntimeContractError) as caught:
        FinalSummary.from_mapping({})
    assert caught.value.code == "invalid_summary"


def test_clean_stop_requires_every_pending_field_to_be_resolved():
    clean = _summary()
    conclusion = derive_stop_conclusion(
        clean,
        strategy_uuid=clean.strategy_uuid,
        run_id=clean.run_id,
        process=clean.process,
    )
    assert conclusion.state is UnitState.STOPPED
    assert conclusion.clean is True
    assert conclusion.pending_fields == ()


def test_working_orders_and_write_in_flight_are_reported_separately():
    working = _summary(working_orders_unresolved=True)
    conclusion = derive_stop_conclusion(
        working,
        strategy_uuid=working.strategy_uuid,
        run_id=working.run_id,
        process=working.process,
    )
    assert conclusion.state is UnitState.STOPPED_WITH_WORKING_ORDERS
    assert conclusion.clean is False
    assert conclusion.pending_fields == ("working_orders",)

    write = _summary(write_in_flight_unresolved=True)
    conclusion = derive_stop_conclusion(
        write,
        strategy_uuid=write.strategy_uuid,
        run_id=write.run_id,
        process=write.process,
    )
    assert conclusion.state is UnitState.STOPPED_WITH_WRITE_IN_FLIGHT
    assert conclusion.pending_fields == ("write_in_flight",)

    both = _summary(working_orders_unresolved=True, write_in_flight_unresolved=True)
    conclusion = derive_stop_conclusion(
        both,
        strategy_uuid=both.strategy_uuid,
        run_id=both.run_id,
        process=both.process,
    )
    # The write-in-flight state does not erase the unresolved working-order fact.
    assert conclusion.state is UnitState.STOPPED_WITH_WRITE_IN_FLIGHT
    assert conclusion.pending_fields == ("working_orders", "write_in_flight")


def test_blocked_requires_a_matching_startup_rejection_record():
    blocked = _summary(
        outcome=SummaryOutcome.BLOCKED,
        startup_rejected=True,
        rejection_code="startup_rejected",
    )
    assert (
        derive_stop_conclusion(
            blocked,
            strategy_uuid=blocked.strategy_uuid,
            run_id=blocked.run_id,
            process=blocked.process,
        ).state
        is UnitState.BLOCKED
    )
    unproven = _summary(outcome=SummaryOutcome.BLOCKED, startup_rejected=False)
    assert (
        derive_stop_conclusion(
            unproven,
            strategy_uuid=unproven.strategy_uuid,
            run_id=unproven.run_id,
            process=unproven.process,
        ).state
        is UnitState.UNKNOWN
    )


def test_summary_state_mapping_is_finite():
    for outcome in (
        SummaryOutcome.CRASHED,
        SummaryOutcome.KILLED,
        SummaryOutcome.UNKNOWN,
        SummaryOutcome.STOPPED_WITH_WORKING_ORDERS,
    ):
        summary = _summary(outcome=outcome)
        state = summarize_stop_state(summary)
        assert isinstance(state, UnitState)
        assert state is not UnitState.STOPPED
