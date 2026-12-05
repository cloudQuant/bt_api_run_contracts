"""Runtime supervision configuration contract (iteration 66.04).

These tests define the versioned ``bt_api_runtime/v1`` document before the
implementation exists.  The parser is pure data: it resolves paths against
the document's base directory, refuses unknown keys and non-local bindings,
and records every still-open D66 decision as a finite readiness blocker.
"""

from __future__ import annotations

import json
import ntpath
import os
import posixpath

import pytest

from bt_api_run_contracts import (
    AccessMode,
    ApiConfig,
    GatewayConfig,
    HTTP_JSON_LOOPBACK_BINDS,
    MAX_CONFIG_BYTES,
    MAX_RUNTIME_CONFIG_BYTES,
    MonitorEventsConfig,
    OperatorConfig,
    OperatorRole,
    RestartConfig,
    RuntimeContractError,
    StopConfig,
    UnitConfig,
    UnitKind,
    ValidatedRuntimeConfig,
    decision_blockers,
    parse_runtime_config,
    parse_runtime_config_file,
    require_decisions_resolved,
)


# Use absolute paths in the host's native form.  On Windows a leading "/" is
# root-relative (no drive), which os.path.join treats differently from the
# product's abspath-based resolution and which os.path.isabs rejects on
# Python 3.13+; abspath keeps both sides consistent.
BASE_DIR = os.path.abspath("/opt/bt-runtime/configs")
PYTHON_PATH = os.path.abspath("/usr/bin/python3")


def _unit_yaml(**overrides):
    values = {
        "name": "rb_ma_direct",
        "kind": "strategy",
        "dir": "../examples/007/rb_ma_direct",
        "entry": "run.py",
        "python": PYTHON_PATH,
        "args": ["--config", "config.yaml", "--run-seconds", "0"],
        "env_file": "../secrets/simnow.env",
        "access": "direct",
        "heartbeat_interval_s": 1.0,
        "start_timeout_s": 30.0,
        "stop": {"graceful_timeout_s": 35.0, "kill_timeout_s": 10.0},
        "restart": {"policy": "never"},
    }
    values.update(overrides)
    lines = ["  - name: {}".format(values["name"])]
    for key, value in values.items():
        if key == "name" or value is None:
            continue
        if key == "args":
            lines.append(
                "    args: [{}]".format(", ".join(json.dumps(item) for item in value))
            )
        elif key in ("stop", "restart", "gateway"):
            lines.append("    {}:".format(key))
            for nested_key, nested_value in value.items():
                rendered = (
                    json.dumps(nested_value)
                    if isinstance(nested_value, str)
                    else nested_value
                )
                lines.append("      {}: {}".format(nested_key, rendered))
        elif isinstance(value, str):
            lines.append("    {}: {}".format(key, json.dumps(value)))
        else:
            lines.append("    {}: {}".format(key, value))
    return "\n".join(lines)


def _config(*units, api=None, home="runtime_home", operators=None, monitor=None, extra=""):
    if api is None:
        api = {
            "transport": "http_json",
            "bind": "127.0.0.1",
            "port": 8765,
            "identity_mechanism": "subject_token",
        }
    if operators is None:
        operators = [("alice", "operator", ["*"])]
    if monitor is None:
        monitor = False
    lines = [
        "schema: bt_api_runtime/v1",
        "home: {}".format(json.dumps(home)),
        "api:",
    ]
    for key, value in api.items():
        lines.append(
            "  {}: {}".format(key, json.dumps(value))
            if key == "bind"
            else "  {}: {}".format(key, value)
        )
    lines.append("operators:")
    for name, role, units_scope in operators:
        lines.append("  - name: {}".format(name))
        lines.append("    role: {}".format(role))
        lines.append("    units: [{}]".format(", ".join(json.dumps(item) for item in units_scope)))
    lines.append("monitor_events:")
    lines.append("  enabled: {}".format(str(monitor).lower()))
    lines.append("units:")
    if units:
        lines.extend(units)
    else:
        lines[-1] = "units: []"
    text = "\n".join(lines) + "\n"
    if extra:
        text += extra
    return text


def _parse(text, base_dir=BASE_DIR):
    return parse_runtime_config(text, base_dir=base_dir)


def _code(text, base_dir=BASE_DIR):
    with pytest.raises(RuntimeContractError) as caught:
        _parse(text, base_dir=base_dir)
    return caught.value.code


def test_valid_direct_configuration_resolves_every_relative_path():
    config = _parse(_config(_unit_yaml()))

    unit = config.units[0]
    assert config.schema == "bt_api_runtime/v1"
    assert config.home == os.path.normpath(os.path.join(BASE_DIR, "runtime_home"))
    assert unit.kind is UnitKind.STRATEGY
    assert unit.access is AccessMode.DIRECT
    assert unit.strategy_dir == os.path.normpath(
        os.path.join(BASE_DIR, "../examples/007/rb_ma_direct")
    )
    assert unit.entry == os.path.normpath(os.path.join(unit.strategy_dir, "run.py"))
    assert unit.env_file == os.path.normpath(os.path.join(BASE_DIR, "../secrets/simnow.env"))
    assert unit.args == ("--config", "config.yaml", "--run-seconds", "0")
    assert unit.restart.policy == "never"
    assert config.operators[0].role is OperatorRole.OPERATOR


def test_gateway_unit_requires_and_resolves_its_gateway_section():
    gateway_unit = _unit_yaml(
        name="rb_ma_gateway",
        access="gateway",
        env_file=None,
        gateway={"account_dir": "../gateway/account"},
        stop={
            "graceful_timeout_s": 35.0,
            "drain_timeout_s": 10.0,
            "kill_timeout_s": 5.0,
        },
    )
    config = _parse(_config(gateway_unit))

    unit = config.units[0]
    assert unit.access is AccessMode.GATEWAY
    assert unit.gateway is not None
    assert unit.gateway.account_dir == os.path.normpath(
        os.path.join(BASE_DIR, "../gateway/account")
    )
    assert unit.stop.drain_timeout_s == 10.0


def test_unknown_top_level_and_nested_keys_are_refused():
    assert _code(_config(_unit_yaml(), extra="unexpected: 1\n")) == "unknown_field"
    assert _code(_config(_unit_yaml(mystery=1))) == "unknown_field"
    assert _code(_config(_unit_yaml(stop={"graceful_timeout_s": 1.0, "kill_timeout_s": 1.0, "x": 1}))) == "unknown_field"
    assert _code(_config(_unit_yaml(restart={"policy": "never", "x": 1}))) == "unexpected_restart_parameter"
    api = {
        "transport": "http_json",
        "bind": "127.0.0.1",
        "port": 8765,
        "identity_mechanism": "subject_token",
        "extra": 1,
    }
    assert _code(_config(_unit_yaml(), api=api)) == "unknown_field"


def test_missing_required_fields_are_refused():
    assert _code("home: x\n") == "missing_field"
    text = _config(_unit_yaml()).replace("  port: 8765\n", "")
    assert _code(text) == "missing_field"
    text = _config(_unit_yaml()).replace('    access: "direct"\n', "")
    assert _code(text) == "missing_field"
    text = _config(_unit_yaml()).replace("    heartbeat_interval_s: 1.0\n", "")
    assert _code(text) == "missing_field"


def test_schema_dispatch_never_silently_maps_old_documents():
    assert _code("schema_version: 2\nmode: paper\n") == "not_runtime_config"
    assert _code("schema: bt_api_runtime/v2\n") == "unsupported_schema_version"
    assert _code("schema: 1\n") == "unsupported_schema_version"
    assert _code("schema: bt_api_runtime/v1\nschema_version: 2\n") == "unknown_field"


def test_non_local_bindings_are_refused():
    for bind in ("0.0.0.0", "192.168.1.10", "::", "10.0.0.1"):
        api = {
            "transport": "http_json",
            "bind": bind,
            "port": 8765,
            "identity_mechanism": "subject_token",
        }
        assert _code(_config(_unit_yaml(), api=api)) == "non_loopback_bind", bind


def test_loopback_addresses_and_local_sockets_are_accepted():
    assert HTTP_JSON_LOOPBACK_BINDS == frozenset({"127.0.0.1", "::1"})
    for bind in ("127.0.0.1", "::1"):
        api = {
            "transport": "http_json",
            "bind": bind,
            "port": 8765,
            "identity_mechanism": "subject_token",
        }
        config = _parse(_config(_unit_yaml(), api=api))
        assert config.api.bind == bind

    for rejected_http_bind in (
        "localhost",
        "127.5.2.1",
        "/tmp/bt-runtime.sock",
        r"\\.\pipe\bt-runtime",
        "::1%lo0",
        "::ffff:127.0.0.1",
        "//host.invalid/share",
    ):
        with pytest.raises(RuntimeContractError) as caught:
            ApiConfig("http_json", rejected_http_bind, 8765, "subject_token")
        assert caught.value.code == "non_loopback_bind", rejected_http_bind

    for local_bind in (
        "/tmp/bt-runtime.sock",
        r"\\.\pipe\bt-runtime",
        r"\\?\pipe\bt_runtime.v1",
        "127.5.2.1",
        "localhost",
    ):
        cfg = ApiConfig("local_socket", local_bind, 8765, "subject_token")
        assert cfg.bind == local_bind

    for non_local_socket_bind in (
        "//host.invalid/share",
        "/",
        "/tmp/../bt-runtime.sock",
        r"\\192.168.1.10\pipe\bt-runtime",
        "\\\\.\\pipe\\",
        r"\\.\pipe\nested\bt",
    ):
        with pytest.raises(RuntimeContractError) as caught:
            ApiConfig("local_socket", non_local_socket_bind, 8765, "subject_token")
        assert caught.value.code == "non_loopback_bind", non_local_socket_bind

    with pytest.raises(RuntimeContractError) as unhashable_transport:
        ApiConfig(["http_json"], "127.0.0.1", 8765, "subject_token")  # type: ignore[arg-type]
    assert unhashable_transport.value.code == "invalid_transport"


@pytest.mark.parametrize(
    "field, value",
    (
        ("name", ""),
        ("dir", ""),
        ("entry", ""),
    ),
)
def test_empty_required_unit_values_are_refused(field, value):
    unit = _unit_yaml()
    unit = "\n".join(
        '    {}: "{}"'.format(field, value)
        if line.strip().startswith(field + ":")
        else '  - name: "{}"'.format(value)
        if field == "name" and line.strip().startswith("- name:")
        else line
        for line in unit.splitlines()
    )
    assert _code(_config(unit)) == "empty_value"


def test_empty_home_and_bind_are_refused():
    assert _code(_config(_unit_yaml(), home="")) == "empty_value"
    api = {
        "transport": "http_json",
        "bind": "",
        "port": 8765,
        "identity_mechanism": "subject_token",
    }
    assert _code(_config(_unit_yaml(), api=api)) == "empty_value"


def test_relative_entry_cannot_escape_the_strategy_directory():
    assert _code(_config(_unit_yaml(entry="../run.py"))) == "path_escape"
    assert _code(_config(_unit_yaml(entry="/etc/passwd"))) == "path_escape"


def test_unexpanded_home_and_environment_syntax_is_refused():
    assert _code(_config(_unit_yaml(dir="~/strategy"))) == "invalid_path"
    assert _code(_config(_unit_yaml(dir="$HOME/strategy"))) == "invalid_path"
    assert _code(_config(_unit_yaml(dir="%TEMP%/strategy"))) == "invalid_path"


def test_interpreter_must_be_absolute_and_not_resolved_through_path():
    assert _code(_config(_unit_yaml(python="python3"))) == "invalid_interpreter"
    assert _code(_config(_unit_yaml(python=""))) == "empty_value"


def test_duplicate_names_and_directories_are_refused():
    first = _unit_yaml(name="a", dir="../s/one")
    second = _unit_yaml(name="b", dir="../s/two")
    assert len(_parse(_config(first, second)).units) == 2
    assert _code(_config(first, _unit_yaml(name="a", dir="../s/two"))) == "duplicate_unit_name"
    assert _code(_config(first, _unit_yaml(name="b", dir="../s/one"))) == "duplicate_strategy_dir"
    assert (
        _code(_config(first, _unit_yaml(name="b", dir="../s/one/../one")))
        == "duplicate_strategy_dir"
    )


def test_unit_kinds_are_versioned_and_service_kinds_are_not_implemented():
    for kind in ("gateway", "risk", "execution", "monitor"):
        assert _code(_config(_unit_yaml(kind=kind))) == "unit_kind_unsupported"
    assert _code(_config(_unit_yaml(kind="strategy_v2"))) == "invalid_unit_kind"


def test_access_mode_rules():
    assert _code(_config(_unit_yaml(access="paper"))) == "invalid_access"
    assert _code(_config(_unit_yaml(access="gateway"))) == "gateway_section_required"
    assert _code(_config(_unit_yaml(gateway={"account_dir": "../gw"}))) == "gateway_section_not_allowed"
    gateway_env = _unit_yaml(
        access="gateway",
        env_file="../secret.env",
        gateway={"account_dir": "../gw"},
        stop={
            "graceful_timeout_s": 1.0,
            "drain_timeout_s": 1.0,
            "kill_timeout_s": 1.0,
        },
    )
    assert _code(_config(gateway_env)) == "gateway_credentials_not_allowed"


def test_drain_timeout_is_gateway_only():
    direct_with_drain = _unit_yaml(
        stop={
            "graceful_timeout_s": 1.0,
            "drain_timeout_s": 1.0,
            "kill_timeout_s": 1.0,
        }
    )
    assert _code(_config(direct_with_drain)) == "unexpected_drain_timeout"


@pytest.mark.parametrize(
    "key, value",
    (
        ("heartbeat_interval_s", "0"),
        ("heartbeat_interval_s", "-1"),
        ("heartbeat_interval_s", "true"),
        ("heartbeat_interval_s", '"1.0"'),
        ("heartbeat_interval_s", ".nan"),
        ("start_timeout_s", "0"),
    ),
)
def test_timeouts_are_positive_finite_numbers(key, value):
    unit = _unit_yaml()
    unit = "\n".join(
        "    {}: {}".format(key, value) if line.strip().startswith(key + ":") else line
        for line in unit.splitlines()
    )
    assert _code(_config(unit)) == "invalid_timeout"


def test_restart_policy_never_is_the_only_frozen_value():
    assert _code(_config(_unit_yaml(restart={"policy": "on_failure"}))) == "restart_policy_decision_pending"
    assert _code(_config(_unit_yaml(restart={"policy": "always"}))) == "invalid_restart_policy"
    assert _code(_config(_unit_yaml(restart={"policy": "never", "max_attempts": 3}))) == (
        "unexpected_restart_parameter"
    )


def test_operators_and_roles_are_the_adopted_three_tier_model():
    assert _code(_config(_unit_yaml(), operators=[("root", "superuser", ["*"])])) == "invalid_role"
    assert _code(_config(_unit_yaml(), operators=[("alice", "operator", ["*"]), ("alice", "viewer", ["*"])])) == (
        "duplicate_operator"
    )
    non_string_scope = _config(_unit_yaml()).replace('units: ["*"]', "units: [1]")
    assert _code(non_string_scope) == "invalid_operator"
    config = _parse(_config())
    # D66-14 option a was adopted on 2026-11-16: viewer/operator/admin per unit.
    assert "operator_model_decision_pending" not in decision_blockers(config)
    assert [operator.role for operator in config.operators] == [OperatorRole.OPERATOR]


def test_monitor_events_requires_an_explicit_boolean():
    config = _parse(_config(_unit_yaml(), monitor=False))
    assert config.monitor_events.enabled is False
    text = _config(_unit_yaml()).replace("  enabled: false", '  enabled: "false"')
    assert _code(text) == "invalid_monitor_events"


def test_credential_channel_and_open_decisions_are_reported_not_guessed():
    config = _parse(_config(_unit_yaml()))
    blockers = decision_blockers(config)
    # D66-03 option a (loopback HTTP/JSON) and the subject-token identity
    # mechanism were adopted on 2026-11-16, so only decisions that are still
    # open remain reported.
    assert "control_transport_decision_pending" not in blockers
    assert "identity_mechanism_decision_pending" not in blockers
    assert "credential_channel_decision_pending" in blockers
    with pytest.raises(RuntimeContractError) as caught:
        require_decisions_resolved(config)
    assert caught.value.code == "credential_channel_decision_pending"
    assert "credential_channel_decision_pending" in caught.value.blockers

    other_transport = _parse(
        _config(
            _unit_yaml(),
            api={
                "transport": "service_host",
                "bind": "127.0.0.1",
                "port": 8765,
                "identity_mechanism": "subject_token",
            },
        )
    )
    assert "control_transport_decision_pending" in decision_blockers(other_transport)

    other_identity = _parse(
        _config(
            _unit_yaml(),
            api={
                "transport": "http_json",
                "bind": "127.0.0.1",
                "port": 8765,
                "identity_mechanism": "os_subject",
            },
        )
    )
    assert "identity_mechanism_decision_pending" in decision_blockers(other_identity)

    gateway = _parse(
        _config(
            "\n".join(
                line
                for line in _unit_yaml(
                    name="gw",
                    access="gateway",
                    env_file=None,
                    stop={
                        "graceful_timeout_s": 1.0,
                        "drain_timeout_s": 1.0,
                        "kill_timeout_s": 1.0,
                    },
                    gateway={"account_dir": "../gw"},
                ).splitlines()
                if "env_file: None" not in line
            )
        )
    )
    assert "gateway_control_port_decision_pending" in decision_blockers(gateway)


def test_file_parser_uses_the_document_directory_and_finite_io_codes(tmp_path):
    (tmp_path / "cfg").mkdir()
    path = tmp_path / "cfg" / "runtime.yaml"
    path.write_text(_config(_unit_yaml()), encoding="utf-8")
    config = parse_runtime_config_file(path)
    assert config.home == os.path.normpath(str(tmp_path / "cfg" / "runtime_home"))

    with pytest.raises(RuntimeContractError) as missing:
        parse_runtime_config_file(tmp_path / "cfg" / "missing.yaml")
    assert missing.value.code == "config_not_found"

    with pytest.raises(RuntimeContractError) as directory:
        parse_runtime_config_file(tmp_path / "cfg")
    assert directory.value.code == "config_unreadable"


def test_document_input_guards_reuse_the_contract_loader():
    assert _code(b"") == "invalid_yaml"
    with pytest.raises(RuntimeContractError) as caught:
        _parse(42)
    assert caught.value.code == "invalid_input_type"
    duplicate = _config(_unit_yaml()) + "home: other\n"
    assert _code(duplicate) == "duplicate_key"
    multiple = _config(_unit_yaml()) + "---\nhome: other\n"
    assert _code(multiple) == "multiple_documents"
    alias = _config(_unit_yaml()) + "x: &a 1\n"
    assert _code(alias) == "invalid_yaml"


def test_configuration_is_immutable_and_round_trips_its_unit_records():
    config = _parse(_config(_unit_yaml()))
    unit = config.units[0]
    with pytest.raises(Exception):
        unit.name = "other"  # type: ignore[misc]
    assert config.units == (unit,)
    assert unit.to_mapping()["name"] == unit.name


def test_runtime_config_enforces_256_kib_limit_and_bounded_file_reads(tmp_path, monkeypatch):
    base_doc = _config(_unit_yaml()) + "# "
    base_bytes = len(base_doc.encode("utf-8"))

    above_64k = base_doc + ("a" * (MAX_CONFIG_BYTES - base_bytes + 32)) + "\n"
    assert len(above_64k.encode("utf-8")) > MAX_CONFIG_BYTES
    assert _parse(above_64k).units[0].name == "rb_ma_direct"

    exact_m1 = base_doc + ("a" * (MAX_RUNTIME_CONFIG_BYTES - base_bytes - 2)) + "\n"
    exact = base_doc + ("a" * (MAX_RUNTIME_CONFIG_BYTES - base_bytes - 1)) + "\n"
    over_by_one = base_doc + ("a" * (MAX_RUNTIME_CONFIG_BYTES - base_bytes)) + "\n"
    assert len(exact_m1.encode("utf-8")) == MAX_RUNTIME_CONFIG_BYTES - 1
    assert len(exact.encode("utf-8")) == MAX_RUNTIME_CONFIG_BYTES
    assert len(over_by_one.encode("utf-8")) == MAX_RUNTIME_CONFIG_BYTES + 1

    assert _parse(exact_m1).units[0].name == "rb_ma_direct"
    assert _parse(exact).units[0].name == "rb_ma_direct"
    assert _parse(exact.encode("utf-8")).units[0].name == "rb_ma_direct"
    assert _code(over_by_one) == "input_too_large"
    assert _code(over_by_one.encode("utf-8")) == "input_too_large"

    exact_file = tmp_path / "exact_256k.yaml"
    exact_file.write_bytes(exact.encode("utf-8"))
    assert parse_runtime_config_file(exact_file).units[0].name == "rb_ma_direct"

    oversized_file = tmp_path / "oversized_runtime.yaml"
    oversized_file.write_bytes(over_by_one.encode("utf-8") + (b"z" * 100_000))

    read_lengths = []
    real_open = type(oversized_file).open

    class _CountingReader:
        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return self._inner.__exit__(exc_type, exc, tb)

        def read(self, size=-1):
            chunk = self._inner.read(size)
            read_lengths.append((size, len(chunk)))
            return chunk

    def _wrapped_open(self_path, *args, **kwargs):
        return _CountingReader(real_open(self_path, *args, **kwargs))

    monkeypatch.setattr(type(oversized_file), "open", _wrapped_open)
    with pytest.raises(RuntimeContractError) as caught:
        parse_runtime_config_file(oversized_file)
    assert caught.value.code == "input_too_large"
    assert read_lengths == [(MAX_RUNTIME_CONFIG_BYTES + 1, MAX_RUNTIME_CONFIG_BYTES + 1)]


@pytest.mark.parametrize(
    "bad_path, expected_code",
    (
        (None, "invalid_path"),
        (123, "invalid_path"),
        (b"/tmp/runtime.yaml", "invalid_path"),
        ("bad\x00path.yaml", "invalid_path"),
        ("bad\npath.yaml", "invalid_path"),
        ("", "empty_value"),
    ),
)
def test_runtime_config_path_and_base_dir_reject_non_text_and_control_chars(
    bad_path, expected_code
):
    doc = _config(_unit_yaml())
    with pytest.raises(RuntimeContractError) as caught_base:
        parse_runtime_config(doc, base_dir=bad_path)
    assert caught_base.value.code == expected_code

    with pytest.raises(RuntimeContractError) as caught_file:
        parse_runtime_config_file(bad_path)
    assert caught_file.value.code == expected_code


def test_unit_and_runtime_dto_roundtrip_and_persistence_validation():
    gateway_unit = _unit_yaml(
        name="rb_ma_gateway",
        dir="../examples/008/rb_ma_gateway",
        access="gateway",
        env_file=None,
        gateway={"account_dir": "../gateway/account"},
        stop={
            "graceful_timeout_s": 35.0,
            "drain_timeout_s": 10.0,
            "kill_timeout_s": 5.0,
        },
    )
    config = _parse(_config(_unit_yaml(), gateway_unit))
    direct_mapping = config.units[0].to_mapping()
    gateway_mapping = config.units[1].to_mapping()
    assert UnitConfig.from_mapping(direct_mapping) == config.units[0]
    assert UnitConfig.from_mapping(gateway_mapping) == config.units[1]
    assert ValidatedRuntimeConfig.from_mapping(config.to_mapping()) == config

    outside_entry = dict(direct_mapping, entry=os.path.abspath("/outside_root/other.py"))
    with pytest.raises(RuntimeContractError) as escaped:
        UnitConfig.from_mapping(outside_entry)
    assert escaped.value.code == "path_escape"

    parent_escape = dict(
        direct_mapping,
        entry=direct_mapping["strategy_dir"] + "/../../outside.py",
    )
    with pytest.raises(RuntimeContractError) as escaped_dotdot:
        UnitConfig.from_mapping(parent_escape)
    assert escaped_dotdot.value.code == "path_escape"

    same_as_dir = dict(direct_mapping, entry=direct_mapping["strategy_dir"])
    with pytest.raises(RuntimeContractError) as entry_is_dir:
        UnitConfig.from_mapping(same_as_dir)
    assert entry_is_dir.value.code == "path_escape"

    bad_timeout = dict(direct_mapping, start_timeout_s=-5.0)
    with pytest.raises(RuntimeContractError) as timeout_err:
        UnitConfig.from_mapping(bad_timeout)
    assert timeout_err.value.code == "invalid_timeout"

    bad_heartbeat = dict(direct_mapping, heartbeat_interval_s=0.0)
    with pytest.raises(RuntimeContractError) as hb_err:
        UnitConfig.from_mapping(bad_heartbeat)
    assert hb_err.value.code == "invalid_timeout"

    too_many_args = dict(direct_mapping, args=["x"] * 65)
    with pytest.raises(RuntimeContractError) as args_err:
        UnitConfig.from_mapping(too_many_args)
    assert args_err.value.code == "invalid_args"

    too_many_env = dict(direct_mapping, env_allow=["VAR_{}".format(i) for i in range(65)])
    with pytest.raises(RuntimeContractError) as env_err:
        UnitConfig.from_mapping(too_many_env)
    assert env_err.value.code == "invalid_env_allow"

    bad_interpreter = dict(direct_mapping, interpreter="python3")
    with pytest.raises(RuntimeContractError) as interp_err:
        UnitConfig.from_mapping(bad_interpreter)
    assert interp_err.value.code == "invalid_interpreter"

    stop_extra = dict(
        direct_mapping,
        stop={
            "graceful_timeout_s": 1.0,
            "kill_timeout_s": 1.0,
            "drain_timeout_s": None,
            "extra": 1,
        },
    )
    with pytest.raises(RuntimeContractError) as stop_extra_err:
        UnitConfig.from_mapping(stop_extra)
    assert stop_extra_err.value.code == "unknown_field"

    missing_unit_key = dict(direct_mapping)
    del missing_unit_key["entry"]
    with pytest.raises(RuntimeContractError) as missing_err:
        UnitConfig.from_mapping(missing_unit_key)
    assert missing_err.value.code == "missing_field"

    with pytest.raises(RuntimeContractError) as bad_gw_obj:
        UnitConfig(
            name="gw_bad",
            kind=UnitKind.STRATEGY,
            strategy_dir=direct_mapping["strategy_dir"],
            entry=direct_mapping["entry"],
            interpreter=direct_mapping["interpreter"],
            args=(),
            access=AccessMode.GATEWAY,
            heartbeat_interval_s=1.0,
            start_timeout_s=5.0,
            stop=StopConfig(1.0, 1.0, 1.0),
            gateway="not_gateway_config",  # type: ignore[arg-type]
        )
    assert bad_gw_obj.value.code == "gateway_section_invalid"

    with pytest.raises(RuntimeContractError) as bad_restart:
        RestartConfig(policy=123)  # type: ignore[arg-type]
    assert bad_restart.value.code == "invalid_restart_policy"

    with pytest.raises(RuntimeContractError) as bad_ops_list:
        ValidatedRuntimeConfig(
            schema="bt_api_runtime/v1",
            home=config.home,
            api=config.api,
            operators=[None],  # type: ignore[arg-type]
            monitor_events=MonitorEventsConfig(False),
            units=config.units,
        )
    assert bad_ops_list.value.code == "invalid_operator"

    op = OperatorConfig("alice", OperatorRole.OPERATOR, ("*",))
    with pytest.raises(RuntimeContractError) as dup_ops:
        ValidatedRuntimeConfig(
            schema="bt_api_runtime/v1",
            home=config.home,
            api=config.api,
            operators=(op, op),
            monitor_events=MonitorEventsConfig(False),
            units=config.units,
        )
    assert dup_ops.value.code == "duplicate_operator"

    assert GatewayConfig(os.path.abspath("/opt/gw/../gw_norm")).account_dir == os.path.abspath(
        "/opt/gw_norm"
    )


def test_entry_containment_follows_platform_case_semantics_on_windows_and_posix():
    from bt_api_run_contracts.runtime_config import _resolve_entry

    win_root = r"C:\bt\strategies\alpha"
    assert (
        _resolve_entry(r"C:\bt\strategies\alpha\run.py", win_root, path_module=ntpath)
        == r"C:\bt\strategies\alpha\run.py"
    )
    assert (
        _resolve_entry(r"c:\bt\strategies\alpha\run.py", win_root, path_module=ntpath)
        == r"c:\bt\strategies\alpha\run.py"
    )
    assert (
        _resolve_entry(r"C:\BT\STRATEGIES\ALPHA\sub\run.py", win_root, path_module=ntpath)
        == r"C:\BT\STRATEGIES\ALPHA\sub\run.py"
    )
    for invalid_win_entry in (
        r"c:\bt\strategies\alpha",
        r"C:\bt\strategies\alpha_other\run.py",
        r"D:\bt\strategies\alpha\run.py",
        r"..\other\run.py",
    ):
        with pytest.raises(RuntimeContractError) as caught:
            _resolve_entry(invalid_win_entry, win_root, path_module=ntpath)
        assert caught.value.code == "path_escape", invalid_win_entry

    posix_root = "/opt/bt/strategies/alpha"
    assert (
        _resolve_entry("/opt/bt/strategies/alpha/run.py", posix_root, path_module=posixpath)
        == "/opt/bt/strategies/alpha/run.py"
    )
    with pytest.raises(RuntimeContractError) as posix_case:
        _resolve_entry("/opt/bt/Strategies/alpha/run.py", posix_root, path_module=posixpath)
    assert posix_case.value.code == "path_escape"


def test_huge_int_timeouts_unit_lookup_and_error_serialization_stay_finite():
    import copy
    import pickle

    huge_int = str(10 ** 400)
    unit = _unit_yaml()
    unit_huge = "\n".join(
        "    start_timeout_s: {}".format(huge_int)
        if line.strip().startswith("start_timeout_s:")
        else line
        for line in unit.splitlines()
    )
    assert _code(_config(unit_huge)) == "invalid_timeout"

    for kwargs in (
        {"graceful_timeout_s": 10 ** 400, "kill_timeout_s": 1.0},
        {"graceful_timeout_s": 1.0, "kill_timeout_s": 10 ** 400},
        {"graceful_timeout_s": 1.0, "kill_timeout_s": 1.0, "drain_timeout_s": 10 ** 400},
        {"graceful_timeout_s": 86400.1, "kill_timeout_s": 1.0},
    ):
        with pytest.raises(RuntimeContractError) as stop_err:
            StopConfig(**kwargs)
        assert stop_err.value.code == "invalid_timeout"

    assert StopConfig(86400, 1).graceful_timeout_s == 86400.0

    config = _parse(_config(_unit_yaml()))
    assert config.unit("rb_ma_direct").name == "rb_ma_direct"
    for missing_name in ("missing_unit", 123):
        with pytest.raises(RuntimeContractError) as missing_err:
            config.unit(missing_name)  # type: ignore[arg-type]
        assert missing_err.value.code == "unit_not_found"
        assert "not found" in str(missing_err.value)

    err = RuntimeContractError(
        "credential_channel_decision_pending",
        blockers=("credential_channel_decision_pending", "unregistered-secret-text"),
    )
    assert err.blockers == ("credential_channel_decision_pending",)
    for restored in (pickle.loads(pickle.dumps(err)), copy.copy(err), copy.deepcopy(err)):
        assert restored.code == err.code
        assert restored.blockers == err.blockers
        assert str(restored) == str(err)
    assert RuntimeContractError(["unhashable"]).code == "runtime_contract_invalid"  # type: ignore[arg-type]
    for non_seq_blockers in (None, 123, "invalid_type", b"invalid_type"):
        assert RuntimeContractError("invalid_type", blockers=non_seq_blockers).blockers == ()  # type: ignore[arg-type]
    deduped = RuntimeContractError(
        "invalid_type",
        blockers=[
            "credential_channel_decision_pending",
            "credential_channel_decision_pending",
            "control_transport_decision_pending",
            "secret-leak",
        ],  # type: ignore[arg-type]
    )
    assert deduped.blockers == (
        "credential_channel_decision_pending",
        "control_transport_decision_pending",
    )
    assert RuntimeContractError(
        "invalid_type",
        blockers={"gateway_control_port_decision_pending", "credential_channel_decision_pending"},  # type: ignore[arg-type]
    ).blockers == (
        "credential_channel_decision_pending",
        "gateway_control_port_decision_pending",
    )


def test_runtime_dtos_forbid_subclassing_redact_repr_and_bound_operator_units():
    config = _parse(_config(_unit_yaml()))
    unit = config.units[0]
    assert "simnow.env" not in repr(unit)
    assert unit.strategy_dir not in repr(unit)
    assert repr(unit) == "UnitConfig(name='rb_ma_direct', kind='strategy', access='direct')"
    assert config.home not in repr(config)
    assert repr(config) == "ValidatedRuntimeConfig(schema='bt_api_runtime/v1', unit_count=1)"

    for dto_cls in (
        ApiConfig,
        OperatorConfig,
        MonitorEventsConfig,
        StopConfig,
        RestartConfig,
        GatewayConfig,
        UnitConfig,
        ValidatedRuntimeConfig,
    ):
        with pytest.raises(TypeError):
            type(f"Sub{dto_cls.__name__}", (dto_cls,), {})

    assert len(OperatorConfig("alice", OperatorRole.OPERATOR, tuple(f"u{i}" for i in range(128))).units) == 128
    with pytest.raises(RuntimeContractError) as op_over:
        OperatorConfig("alice", OperatorRole.OPERATOR, tuple(f"u{i}" for i in range(129)))
    assert op_over.value.code == "invalid_operator"
    assert (
        _code(_config(_unit_yaml(), operators=[("alice", "operator", [f"u{i}" for i in range(129)])]))
        == "invalid_operator"
    )
