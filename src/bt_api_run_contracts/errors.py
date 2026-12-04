"""Safe, value-free errors for the run configuration contract."""

from typing import Dict


_MESSAGES: Dict[str, str] = {
    "invalid_input_type": "Config must be text or UTF-8 bytes.",
    "input_too_large": "Config exceeds the maximum input size.",
    "invalid_utf8": "Config must be valid UTF-8 text.",
    "invalid_yaml": "Config YAML is invalid or uses an unsupported feature.",
    "duplicate_key": "Config contains a duplicate mapping key.",
    "multiple_documents": "Config must contain exactly one YAML document.",
    "document_too_complex": "Config exceeds the YAML complexity limit.",
    "invalid_schema": "Config must be a mapping that follows the supported schema.",
    "missing_field": "Config is missing a required field.",
    "unknown_field": "Config contains an unknown field.",
    "invalid_schema_version": "Config schema version is invalid.",
    "unsupported_schema_version": "Config schema version is not supported.",
    "invalid_mode": "Config mode is invalid.",
    "mode_deferred": "This mode is recognized but deferred and cannot produce a run config.",
    "invalid_environment": "Config environment is invalid.",
    "environment_mismatch": "Config mode and environment do not match.",
    "invalid_references": "Config references must be a mapping of symbolic identifiers.",
    "invalid_reference": "Config contains an invalid symbolic reference.",
    "invalid_strategy_parameters": (
        "Strategy parameters must be a bounded mapping of pure-data values."
    ),
    "strategy_parameters_too_large": "Config contains too many strategy parameters.",
    "invalid_strategy_parameter_name": "Config contains an invalid strategy parameter name.",
    "invalid_strategy_parameter_value": (
        "Config contains an invalid or out-of-bounds strategy parameter value."
    ),
    "invalid_capabilities": (
        "Requested capabilities must be a bounded sequence of known identifiers."
    ),
    "unknown_capability": "Config requests an unsupported capability.",
    "duplicate_capability": "Config requests a capability more than once.",
    "capability_mode_mismatch": (
        "A requested write capability does not match the selected mode."
    ),
    "invalid_plugins": "Config plugins must be a mapping of symbolic identifiers to booleans.",
    "invalid_plugin_name": "Config contains an invalid plugin identifier.",
    "invalid_plugin_value": "Every plugin value must be an explicit YAML boolean.",
    "invalid_registry": "Trusted route registry is invalid.",
    "empty_registry": "Trusted route registry must contain at least one route.",
    "invalid_route": "Trusted route binding is invalid.",
    "duplicate_route": "Trusted route registry contains a duplicate complete binding.",
    "cross_environment_reference": (
        "A sensitive route reference is reused across paper and live environments."
    ),
    "invalid_resolution_input": "Reference resolution requires a validated run config.",
    "plan_mismatch": "Resolved plan does not match the supplied run config.",
    "direct_plan_construction": "Resolved plans cannot be constructed through the public API.",
    "unregistered_route": "No trusted route is registered for this provider.",
    "route_environment_mismatch": (
        "No trusted route is registered for this provider and environment."
    ),
    "route_mismatch": "Run config references do not match the trusted route binding.",
    "plugin_resolution_deferred": "Enabled plugins cannot be resolved by this route registry.",
    "capability_not_declared": (
        "A requested read capability is not declared for the exact trusted route."
    ),
    "capability_resolution_deferred": (
        "Write capability resolution is deferred; no executable plan is produced."
    ),
    "missing_strategy_parameter": (
        "A required strategy parameter is missing from the static parameter contract."
    ),
    "unknown_strategy_parameter": (
        "A strategy parameter is not declared by the static parameter contract."
    ),
    "strategy_parameter_type_mismatch": (
        "A strategy parameter does not match its static top-level type contract."
    ),
    "plan_version_mismatch": "The plan and validated config schema versions do not match.",
}


class RunConfigError(ValueError):
    """A sanitized configuration error with a stable, non-sensitive code."""

    def __init__(self, code: str) -> None:
        if type(code) is not str or code not in _MESSAGES:
            code = "invalid_schema"
        self.code = code
        super().__init__(_MESSAGES[code])

    def __reduce__(self):
        return (self.__class__, (self.code,))


#: Finite vocabulary for the iteration-66 runtime supervision contract.  Any
#: code outside this set collapses to ``runtime_contract_invalid`` so callers
#: never observe an invented or value-bearing diagnostic.
RUNTIME_ERROR_CODES = frozenset(
    {
        "runtime_contract_invalid",
        # document / loader faults
        "invalid_input_type",
        "input_too_large",
        "invalid_utf8",
        "invalid_yaml",
        "duplicate_key",
        "multiple_documents",
        "document_too_complex",
        "invalid_schema",
        "missing_field",
        "unknown_field",
        "unsupported_schema_version",
        "invalid_schema_version",
        "not_runtime_config",
        "config_not_found",
        "config_unreadable",
        # scalar shape
        "empty_value",
        "invalid_type",
        "invalid_name",
        "invalid_path",
        "path_escape",
        "invalid_interpreter",
        "non_loopback_bind",
        "invalid_transport",
        "invalid_port",
        "invalid_timeout",
        "invalid_restart_policy",
        "restart_policy_decision_pending",
        "unexpected_restart_parameter",
        "gateway_section_required",
        "gateway_section_not_allowed",
        "gateway_section_invalid",
        "gateway_credentials_not_allowed",
        "unexpected_drain_timeout",
        "invalid_unit_kind",
        "unit_kind_unsupported",
        "invalid_access",
        "invalid_operator",
        "invalid_role",
        "invalid_monitor_events",
        "invalid_args",
        "invalid_env_allow",
        "duplicate_unit_name",
        "duplicate_strategy_dir",
        "duplicate_operator",
        "unit_not_found",
        "credential_channel_decision_pending",
        # open user decisions are reported, never guessed
        "control_transport_decision_pending",
        "identity_mechanism_decision_pending",
        "operator_model_decision_pending",
        "gateway_control_port_decision_pending",
        # commands / events
        "invalid_command",
        "invalid_command_id",
        "unknown_action",
        "invalid_target",
        "invalid_actor",
        "invalid_reason",
        "invalid_parameter",
        "secret_field_rejected",
        "value_not_json_safe",
        "invalid_event",
        "unknown_result_code",
        "invalid_state",
        # state machine / summaries
        "invalid_state_transition",
        "invalid_summary",
        "summary_identity_mismatch",
    }
)

#: Finite lifecycle result codes.  The runtime refuses to emit a code outside
#: this set; ``COMMAND_STATUS`` still carries the command state separately.
RESULT_CODES = frozenset(
    {
        # success / acceptance
        "started",
        "stopped",
        "stopped_with_working_orders",
        "stopped_with_write_in_flight",
        "blocked",
        "killed",
        "crashed",
        "lost",
        "restarted",
        "applied",
        "adopted",
        "stop_requested",
        "confirmation_required",
        "start_preflight_blocked",
        "preflight_snapshot_unstable",
        "start_set_partial",
        "unit_configuration_mismatch",
        # registration and identity
        "not_registered",
        "unit_not_found",
        "already_registered",
        "duplicate_strategy_dir",
        "duplicate_strategy_uuid",
        "unit_kind_unsupported",
        "identity_not_initialized",
        "identity_mismatch",
        "identity_corrupt",
        "identity_unavailable",
        "strategy_dir_missing",
        "entry_missing",
        "interpreter_unavailable",
        "init_gateway_only",
        "init_target_invalid",
        "init_attempt_unknown",
        # launch guards
        "credential_channel_decision_pending",
        "forbidden_launch_argument",
        "launch_argument_conflict",
        "heartbeat_interval_out_of_range",
        "spawn_failed",
        "already_running",
        "not_running",
        "already_stopping",
        "previous_run_unresolved",
        # process identity and dispatch
        "process_identity_unverifiable",
        "pid_identity_mismatch",
        "pid_reused",
        "stop_channel_unproven",
        "signal_failed",
        "stop_file_unavailable",
        "stop_file_invalid",
        "stop_file_conflict",
        "stop_request_published",
        "cooperative_stop_timeout",
        "kill_unconfirmed",
        "delivered",
        # stop timing / budget
        "graceful_timeout",
        "stop_timeout",
        "budget_unproven",
        "cross_boot_recovery_unproven",
        "force_requires_operator",
        # gateway control port (63.12 wire; Runtime client 66.07)
        "pause_requires_gateway",
        "resume_requires_gateway",
        "gateway_control_port_unavailable",
        # The Runtime acts only as the delegated operator's limited proxy: a
        # proof that is absent, revoked, expired or malformed, an operator
        # other than the delegation's, and any operator-only control
        # operation are finite refusals and never a forwarded request.
        "gateway_control_proof_unavailable",
        "gateway_control_proof_expired",
        "gateway_control_proof_malformed",
        "gateway_control_operator_denied",
        "gateway_control_operation_denied",
        "kill_switch_owner_unavailable",
        "kill_switch_rejected",
        "kill_switch_partial",
        "kill_switch_unknown",
        # summary / records
        "summary_invalid",
        "summary_missing",
        "cancellation_unknown",
        "run_record_corrupt",
        "runtime_record_unknown",
        # runtime-level
        "single_instance_lock_held",
        "strategy_state_write_refused",
        "registry_corrupt",
        "dispatch_result_unknown",
        "idempotency_conflict",
        "invalid_parameter",
        "invalid_state",
        "status_unknown",
        "aborted",
        "runtime_error",
    }
)

_RUNTIME_MESSAGES: Dict[str, str] = {
    "runtime_contract_invalid": "Runtime contract value is invalid.",
    "invalid_input_type": "Runtime document must be text or UTF-8 bytes.",
    "input_too_large": "Runtime document exceeds the maximum input size.",
    "invalid_utf8": "Runtime document must be valid UTF-8 text.",
    "invalid_yaml": "Runtime YAML is invalid or uses an unsupported feature.",
    "duplicate_key": "Runtime document contains a duplicate mapping key.",
    "multiple_documents": "Runtime document must contain exactly one YAML document.",
    "document_too_complex": "Runtime document exceeds the YAML complexity limit.",
    "invalid_schema": "Runtime document must be a mapping that follows the schema.",
    "missing_field": "Runtime document is missing a required field.",
    "unknown_field": "Runtime document contains an unknown field.",
    "unsupported_schema_version": "Runtime document schema version is not supported.",
    "invalid_schema_version": "Runtime document schema version is invalid.",
    "not_runtime_config": "Document is not a bt_api_runtime/v1 configuration.",
    "config_not_found": "Runtime configuration file was not found.",
    "config_unreadable": "Runtime configuration file could not be read.",
    "empty_value": "A required runtime value is empty.",
    "invalid_type": "A runtime value has an invalid type.",
    "invalid_name": "A runtime identifier is invalid.",
    "invalid_path": "A runtime path is invalid or uses unexpanded syntax.",
    "path_escape": "A relative runtime path escapes its allowed root.",
    "invalid_interpreter": "The interpreter must be an explicit absolute path.",
    "non_loopback_bind": "The control interface must bind to a local address.",
    "invalid_transport": "The control transport name is invalid.",
    "invalid_port": "The control interface port is invalid.",
    "invalid_timeout": "A runtime timeout must be a positive finite number.",
    "invalid_restart_policy": "The restart policy name is invalid.",
    "restart_policy_decision_pending": (
        "The non-never restart policy is not frozen by D66-09 yet."
    ),
    "unexpected_restart_parameter": "The never restart policy accepts no parameters.",
    "gateway_section_required": "Gateway access requires a gateway section.",
    "gateway_section_not_allowed": "Direct access cannot declare a gateway section.",
    "gateway_section_invalid": "The gateway section is invalid.",
    "gateway_credentials_not_allowed": "Gateway strategies cannot declare credentials.",
    "unexpected_drain_timeout": "Drain timeout only applies to gateway access.",
    "invalid_unit_kind": "The unit kind is invalid.",
    "unit_kind_unsupported": "This unit kind is not implemented in iteration 66.",
    "invalid_access": "Access must be direct or gateway.",
    "invalid_operator": "An operator entry is invalid.",
    "invalid_role": "The operator role is invalid.",
    "invalid_monitor_events": "Monitor events must declare an explicit boolean.",
    "invalid_args": "Unit arguments must be a bounded sequence of strings.",
    "invalid_env_allow": "The environment allow-list is invalid.",
    "duplicate_unit_name": "Two units share a name.",
    "duplicate_strategy_dir": "Two units point to the same strategy directory.",
    "duplicate_operator": "Two operators share a name.",
    "unit_not_found": "The requested runtime unit was not found.",
    "credential_channel_decision_pending": "D66-11 credential delivery is not frozen.",
    "control_transport_decision_pending": "D66-03 control transport is not frozen.",
    "identity_mechanism_decision_pending": "D66-03/D66-14 identity is not frozen.",
    "operator_model_decision_pending": "D66-14 role model is not frozen.",
    "gateway_control_port_decision_pending": "63.12 gateway control port is not delivered.",
    "invalid_command": "The runtime command is invalid.",
    "invalid_command_id": "The command identifier must be a UUID.",
    "unknown_action": "The command action is not supported.",
    "invalid_target": "The command target is invalid for this action.",
    "invalid_actor": "The authenticated actor label is invalid.",
    "invalid_reason": "A write command requires a bounded reason.",
    "invalid_parameter": "A command parameter is invalid.",
    "secret_field_rejected": "Secret-bearing fields are refused in runtime contracts.",
    "value_not_json_safe": "Runtime details must be bounded pure JSON values.",
    "invalid_event": "The runtime event is invalid.",
    "unknown_result_code": "The result code is outside the finite vocabulary.",
    "invalid_state": "The unit state is invalid.",
    "invalid_state_transition": "The unit state transition is not allowed.",
    "invalid_summary": "The final run summary is invalid.",
    "summary_identity_mismatch": "The final summary does not match this run.",
}


def _sanitize_blockers(blockers: object) -> tuple:
    if isinstance(blockers, (set, frozenset)):
        return tuple(
            sorted(
                item
                for item in blockers
                if type(item) is str and item in RUNTIME_ERROR_CODES
            )
        )
    if not isinstance(blockers, (tuple, list)):
        return ()
    seen = set()
    result = []
    for item in blockers:
        if type(item) is str and item in RUNTIME_ERROR_CODES and item not in seen:
            seen.add(item)
            result.append(item)
    return tuple(result)


def _rebuild_runtime_contract_error(code: str, blockers: tuple) -> "RuntimeContractError":
    return RuntimeContractError(code, blockers=blockers)


class RuntimeContractError(ValueError):
    """A sanitized runtime-contract error with a stable, finite code."""

    def __init__(self, code: str, *, blockers: tuple = ()) -> None:
        if type(code) is not str or code not in RUNTIME_ERROR_CODES:
            code = "runtime_contract_invalid"
        self.code = code
        self.blockers = _sanitize_blockers(blockers)
        super().__init__(_RUNTIME_MESSAGES[code])

    def __reduce__(self):
        return (_rebuild_runtime_contract_error, (self.code, self.blockers))
