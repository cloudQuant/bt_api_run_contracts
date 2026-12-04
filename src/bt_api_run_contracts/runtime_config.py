"""Versioned ``bt_api_runtime/v1`` supervision configuration.

Parsing is pure data.  It resolves relative paths from the document's own
directory, refuses unknown keys and non-local control bindings, and reports
every still-open D66 decision as a finite blocker instead of guessing a value
or silently degrading.
"""

from __future__ import annotations

import ipaddress
import os
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Union

from ._validate import (
    bounded_text,
    env_name,
    positive_timeout,
    raise_error,
)
from .errors import RunConfigError, RuntimeContractError
from .parser import _LoaderFault, _input_text, _load_yaml, _scan_yaml_features
from .states import AccessMode, UnitKind


RUNTIME_CONFIG_SCHEMA = "bt_api_runtime/v1"
MAX_RUNTIME_CONFIG_BYTES = 256 * 1024
MAX_UNITS = 128
MAX_ARGS = 64
MAX_ENV_ALLOW = 64
MAX_OPERATORS = 64

_TRANSPORTS = frozenset({"http_json", "service_host", "local_socket"})
#: D66-03 option a (user approved 2026-11-16): the local control interface is
#: loopback HTTP/JSON.  The remaining transports stay parseable so an operator
#: keeps a finite error for them, but they are not served.
SUPPORTED_CONTROL_TRANSPORTS = frozenset({"http_json"})
HTTP_JSON_LOOPBACK_BINDS = frozenset({"127.0.0.1", "::1"})
#: D66-14 option a with the D66-03 token file: a per-subject bearer token
#: authenticates, the configured operator supplies the role and unit scope.
SUPPORTED_IDENTITY_MECHANISMS = frozenset({"subject_token"})
_SERVICE_KINDS = frozenset({"gateway", "risk", "execution", "monitor"})
_ENV_SYNTAX = re.compile(r"%[^%]+%")
_UNIT_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_LOCAL_NAMED_PIPE = re.compile(r"^\\\\[.?]\\pipe\\[A-Za-z0-9_.-]{1,128}$", re.IGNORECASE)

_TOP_LEVEL_FIELDS = frozenset({"schema", "home", "api", "operators", "monitor_events", "units"})
_API_FIELDS = frozenset({"transport", "bind", "port", "identity_mechanism"})
_OPERATOR_FIELDS = frozenset({"name", "role", "units"})
_STOP_DIRECT_FIELDS = frozenset({"graceful_timeout_s", "kill_timeout_s"})
_STOP_GATEWAY_FIELDS = frozenset(
    {"graceful_timeout_s", "drain_timeout_s", "kill_timeout_s"}
)
_UNIT_FIELDS = frozenset(
    {
        "name",
        "kind",
        "dir",
        "entry",
        "python",
        "args",
        "env_file",
        "env_allow",
        "access",
        "heartbeat_interval_s",
        "start_timeout_s",
        "stop",
        "restart",
        "gateway",
    }
)
_UNIT_REQUIRED = frozenset(
    {
        "name",
        "kind",
        "dir",
        "entry",
        "python",
        "access",
        "heartbeat_interval_s",
        "start_timeout_s",
        "stop",
    }
)


class OperatorRole(str, Enum):
    VIEWER = "viewer"
    OPERATOR = "operator"
    ADMIN = "admin"


@dataclass(frozen=True, repr=False)
class ApiConfig:
    transport: str
    bind: str
    port: int
    identity_mechanism: str

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("ApiConfig cannot be subclassed")

    def __post_init__(self) -> None:
        if type(self.transport) is not str or self.transport not in _TRANSPORTS:
            raise_error("invalid_transport")
        bounded_text(self.bind, code="non_loopback_bind", max_length=256, max_bytes=512)
        if not _is_valid_transport_bind(self.transport, self.bind):
            raise_error("non_loopback_bind")
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise_error("invalid_port")
        bounded_text(self.identity_mechanism, code="invalid_type", max_length=64, max_bytes=128)


@dataclass(frozen=True, repr=False)
class OperatorConfig:
    name: str
    role: OperatorRole
    units: Tuple[str, ...]

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("OperatorConfig cannot be subclassed")

    def __post_init__(self) -> None:
        bounded_text(self.name, code="invalid_operator", max_length=64, max_bytes=128)
        if type(self.role) is not OperatorRole:
            raise_error("invalid_role")
        if type(self.units) is not tuple or len(self.units) > MAX_UNITS:
            raise_error("invalid_operator")
        for scope in self.units:
            bounded_text(scope, code="invalid_operator", max_length=64, max_bytes=128)


@dataclass(frozen=True, repr=False)
class MonitorEventsConfig:
    enabled: bool

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("MonitorEventsConfig cannot be subclassed")

    def __post_init__(self) -> None:
        if type(self.enabled) is not bool:
            raise_error("invalid_monitor_events")


@dataclass(frozen=True, repr=False)
class StopConfig:
    graceful_timeout_s: float
    kill_timeout_s: float
    drain_timeout_s: Optional[float] = None

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("StopConfig cannot be subclassed")

    def __post_init__(self) -> None:
        object.__setattr__(self, "graceful_timeout_s", positive_timeout(self.graceful_timeout_s))
        object.__setattr__(self, "kill_timeout_s", positive_timeout(self.kill_timeout_s))
        if self.drain_timeout_s is not None:
            object.__setattr__(self, "drain_timeout_s", positive_timeout(self.drain_timeout_s))


def _validate_abs_path(value: Any, *, code: str = "invalid_path") -> str:
    text = bounded_text(value, code=code, max_length=4096, max_bytes=8192)
    if text.startswith("~") or "$" in text or _ENV_SYNTAX.search(text):
        raise_error("invalid_path")
    if not os.path.isabs(text):
        raise_error(code)
    return os.path.normpath(text)


@dataclass(frozen=True, repr=False)
class RestartConfig:
    policy: str = "never"

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("RestartConfig cannot be subclassed")

    def __post_init__(self) -> None:
        if type(self.policy) is not str:
            raise_error("invalid_restart_policy")
        if self.policy != "never":
            if self.policy == "on_failure":
                raise_error("restart_policy_decision_pending")
            raise_error("invalid_restart_policy")


@dataclass(frozen=True, repr=False)
class GatewayConfig:
    account_dir: str

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("GatewayConfig cannot be subclassed")

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "account_dir",
            _validate_abs_path(self.account_dir, code="gateway_section_invalid"),
        )


@dataclass(frozen=True, repr=False)
class UnitConfig:
    name: str
    kind: UnitKind
    strategy_dir: str
    entry: str
    interpreter: str
    args: Tuple[str, ...]
    access: AccessMode
    heartbeat_interval_s: float
    start_timeout_s: float
    stop: StopConfig
    restart: RestartConfig = field(default_factory=RestartConfig)
    env_file: Optional[str] = None
    env_allow: Tuple[str, ...] = ()
    gateway: Optional[GatewayConfig] = None

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("UnitConfig cannot be subclassed")

    def __post_init__(self) -> None:
        bounded_text(self.name, code="invalid_name", max_length=64, max_bytes=128)
        if _UNIT_NAME.fullmatch(self.name) is None:
            raise_error("invalid_name")
        if type(self.kind) is not UnitKind:
            raise_error("invalid_unit_kind")
        if self.kind is not UnitKind.STRATEGY:
            raise_error("unit_kind_unsupported")
        strategy_dir = _validate_abs_path(self.strategy_dir, code="invalid_path")
        object.__setattr__(self, "strategy_dir", strategy_dir)
        entry_abs = _validate_abs_path(self.entry, code="invalid_path")
        object.__setattr__(self, "entry", _resolve_entry(entry_abs, strategy_dir))
        object.__setattr__(
            self,
            "interpreter",
            _validate_abs_path(self.interpreter, code="invalid_interpreter"),
        )
        if type(self.args) is not tuple or len(self.args) > MAX_ARGS:
            raise_error("invalid_args")
        for arg in self.args:
            bounded_text(arg, code="invalid_args", max_length=256, max_bytes=512, allow_empty=True)
        if type(self.access) is not AccessMode:
            raise_error("invalid_access")
        object.__setattr__(
            self, "heartbeat_interval_s", positive_timeout(self.heartbeat_interval_s)
        )
        object.__setattr__(
            self, "start_timeout_s", positive_timeout(self.start_timeout_s)
        )
        if type(self.stop) is not StopConfig:
            raise_error("invalid_timeout")
        if type(self.restart) is not RestartConfig:
            raise_error("invalid_restart_policy")
        if self.env_file is not None:
            object.__setattr__(
                self, "env_file", _validate_abs_path(self.env_file, code="invalid_path")
            )
        if type(self.env_allow) is not tuple or len(self.env_allow) > MAX_ENV_ALLOW:
            raise_error("invalid_env_allow")
        for name in self.env_allow:
            env_name(name)
        if self.access is AccessMode.DIRECT:
            if self.gateway is not None:
                raise_error("gateway_section_not_allowed")
            if self.stop.drain_timeout_s is not None:
                raise_error("unexpected_drain_timeout")
        else:
            if self.gateway is None:
                raise_error("gateway_section_required")
            if type(self.gateway) is not GatewayConfig:
                raise_error("gateway_section_invalid")
            if self.stop.drain_timeout_s is None:
                raise_error("missing_field")
            if self.env_file is not None or self.env_allow:
                raise_error("gateway_credentials_not_allowed")

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind.value,
            "strategy_dir": self.strategy_dir,
            "entry": self.entry,
            "interpreter": self.interpreter,
            "args": list(self.args),
            "access": self.access.value,
            "heartbeat_interval_s": self.heartbeat_interval_s,
            "start_timeout_s": self.start_timeout_s,
            "stop": {
                "graceful_timeout_s": self.stop.graceful_timeout_s,
                "kill_timeout_s": self.stop.kill_timeout_s,
                "drain_timeout_s": self.stop.drain_timeout_s,
            },
            "restart": {"policy": self.restart.policy},
            "env_file": self.env_file,
            "env_allow": list(self.env_allow),
            "gateway": None if self.gateway is None else {"account_dir": self.gateway.account_dir},
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "UnitConfig":
        fields = frozenset(
            {
                "name",
                "kind",
                "strategy_dir",
                "entry",
                "interpreter",
                "args",
                "access",
                "heartbeat_interval_s",
                "start_timeout_s",
                "stop",
                "restart",
                "env_file",
                "env_allow",
                "gateway",
            }
        )
        raw = _mapping(raw, fields, fields)
        kind_raw = raw["kind"]
        if type(kind_raw) is not str:
            raise_error("invalid_unit_kind")
        if kind_raw == UnitKind.STRATEGY.value:
            kind = UnitKind.STRATEGY
        elif kind_raw in _SERVICE_KINDS:
            raise_error("unit_kind_unsupported")
        else:
            raise_error("invalid_unit_kind")
        access_raw = raw["access"]
        if type(access_raw) is not str:
            raise_error("invalid_access")
        try:
            access = AccessMode(access_raw)
        except ValueError:
            raise_error("invalid_access")
        gateway = raw["gateway"]
        if gateway is not None:
            if access is AccessMode.DIRECT:
                raise_error("gateway_section_not_allowed")
            if type(gateway) is not dict or set(gateway) != {"account_dir"}:
                raise_error("gateway_section_invalid")
            gateway = GatewayConfig(account_dir=gateway["account_dir"])
        elif access is AccessMode.GATEWAY:
            raise_error("gateway_section_required")
        stop = raw["stop"]
        if type(stop) is not dict:
            raise_error("invalid_timeout")
        if not set(stop).issubset(_STOP_GATEWAY_FIELDS):
            raise_error("unknown_field")
        if not _STOP_DIRECT_FIELDS.issubset(set(stop)):
            raise_error("missing_field")
        drain_timeout = stop.get("drain_timeout_s")
        if access is AccessMode.DIRECT and drain_timeout is not None:
            raise_error("unexpected_drain_timeout")
        if access is AccessMode.GATEWAY and drain_timeout is None:
            raise_error("missing_field")
        restart = raw["restart"]
        if type(restart) is not dict:
            raise_error("invalid_restart_policy")
        if "policy" not in restart:
            raise_error("missing_field")
        if set(restart) != {"policy"}:
            raise_error("unexpected_restart_parameter")
        args = raw["args"]
        if type(args) is not list:
            raise_error("invalid_args")
        env_allow = raw["env_allow"]
        if type(env_allow) is not list:
            raise_error("invalid_env_allow")
        return cls(
            name=raw["name"],
            kind=kind,
            strategy_dir=raw["strategy_dir"],
            entry=raw["entry"],
            interpreter=raw["interpreter"],
            args=tuple(args),
            access=access,
            heartbeat_interval_s=raw["heartbeat_interval_s"],
            start_timeout_s=raw["start_timeout_s"],
            stop=StopConfig(
                graceful_timeout_s=stop["graceful_timeout_s"],
                kill_timeout_s=stop["kill_timeout_s"],
                drain_timeout_s=drain_timeout,
            ),
            restart=RestartConfig(policy=restart["policy"]),
            env_file=raw["env_file"],
            env_allow=tuple(env_allow),
            gateway=gateway,
        )


    def __repr__(self) -> str:
        return "UnitConfig(name={!r}, kind={!r}, access={!r})".format(
            self.name, self.kind.value, self.access.value
        )


@dataclass(frozen=True, repr=False)
class ValidatedRuntimeConfig:
    schema: str
    home: str
    api: ApiConfig
    operators: Tuple[OperatorConfig, ...]
    monitor_events: MonitorEventsConfig
    units: Tuple[UnitConfig, ...]

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("ValidatedRuntimeConfig cannot be subclassed")

    def __post_init__(self) -> None:
        if type(self.schema) is not str or self.schema != RUNTIME_CONFIG_SCHEMA:
            raise_error("unsupported_schema_version")
        object.__setattr__(self, "home", _validate_abs_path(self.home, code="invalid_path"))
        if type(self.api) is not ApiConfig:
            raise_error("invalid_schema")
        if type(self.operators) is not tuple or len(self.operators) > MAX_OPERATORS:
            raise_error("invalid_operator")
        operator_names = set()
        for operator in self.operators:
            if type(operator) is not OperatorConfig:
                raise_error("invalid_operator")
            if operator.name in operator_names:
                raise_error("duplicate_operator")
            operator_names.add(operator.name)
        if type(self.monitor_events) is not MonitorEventsConfig:
            raise_error("invalid_monitor_events")
        if type(self.units) is not tuple or len(self.units) > MAX_UNITS:
            raise_error("invalid_schema")
        names = set()
        directories = set()
        for unit in self.units:
            if type(unit) is not UnitConfig:
                raise_error("invalid_schema")
            if unit.name in names:
                raise_error("duplicate_unit_name")
            names.add(unit.name)
            key = os.path.normcase(os.path.normpath(unit.strategy_dir))
            if key in directories:
                raise_error("duplicate_strategy_dir")
            directories.add(key)

    def unit(self, name: str) -> UnitConfig:
        if type(name) is not str:
            raise_error("unit_not_found")
        for unit in self.units:
            if unit.name == name:
                return unit
        raise_error("unit_not_found")

    def to_mapping(self) -> Dict[str, Any]:
        return {
            "schema": self.schema,
            "home": self.home,
            "api": {
                "transport": self.api.transport,
                "bind": self.api.bind,
                "port": self.api.port,
                "identity_mechanism": self.api.identity_mechanism,
            },
            "operators": [
                {"name": op.name, "role": op.role.value, "units": list(op.units)}
                for op in self.operators
            ],
            "monitor_events": {"enabled": self.monitor_events.enabled},
            "units": [unit.to_mapping() for unit in self.units],
        }

    @classmethod
    def from_mapping(cls, raw: Any) -> "ValidatedRuntimeConfig":
        if type(raw) is not dict:
            raise_error("invalid_schema")
        if "schema" not in raw:
            if "schema_version" in raw:
                raise_error("not_runtime_config")
            raise_error("missing_field")
        schema = raw["schema"]
        if type(schema) is not str or schema != RUNTIME_CONFIG_SCHEMA:
            raise_error("unsupported_schema_version")
        raw = _mapping(raw, _TOP_LEVEL_FIELDS, _TOP_LEVEL_FIELDS)
        api_raw = _mapping(raw["api"], _API_FIELDS, _API_FIELDS)
        api = ApiConfig(
            transport=api_raw["transport"],
            bind=api_raw["bind"],
            port=api_raw["port"],
            identity_mechanism=api_raw["identity_mechanism"],
        )
        operators = _parse_operators(raw["operators"])
        monitor_raw = _mapping(
            raw["monitor_events"], frozenset({"enabled"}), frozenset({"enabled"})
        )
        monitor_events = MonitorEventsConfig(enabled=monitor_raw["enabled"])
        units_raw = raw["units"]
        if type(units_raw) is not list or len(units_raw) > MAX_UNITS:
            raise_error("invalid_schema")
        units = tuple(UnitConfig.from_mapping(item) for item in units_raw)
        return cls(
            schema=schema,
            home=raw["home"],
            api=api,
            operators=operators,
            monitor_events=monitor_events,
            units=units,
        )

    def __repr__(self) -> str:
        return "ValidatedRuntimeConfig(schema={!r}, unit_count={!r})".format(
            self.schema, len(self.units)
        )


def _is_local_bind(value: str) -> bool:
    if value == "localhost":
        return True
    if value.startswith("/") and not value.startswith("//"):
        parts = value.split("/")
        return value != "/" and ".." not in parts
    if _LOCAL_NAMED_PIPE.fullmatch(value) is not None:
        return True
    if "%" in value:
        return False
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return address.is_loopback and getattr(address, "ipv4_mapped", None) is None


def _is_valid_transport_bind(transport: str, value: str) -> bool:
    if transport == "http_json":
        return value in HTTP_JSON_LOOPBACK_BINDS
    return _is_local_bind(value)


def _resolve_relative(value: Any, base_dir: str, *, code: str = "invalid_path") -> str:
    text = bounded_text(value, code=code, max_length=4096, max_bytes=8192)
    if text.startswith("~") or "$" in text or _ENV_SYNTAX.search(text):
        raise_error("invalid_path")
    if os.path.isabs(text):
        return os.path.normpath(text)
    return os.path.normpath(os.path.join(base_dir, text))


def _resolve_entry(value: Any, strategy_dir: str, *, path_module: Any = os.path) -> str:
    text = bounded_text(value, code="invalid_path", max_length=4096, max_bytes=8192)
    if text.startswith("~") or "$" in text or _ENV_SYNTAX.search(text):
        raise_error("invalid_path")
    norm_strategy = path_module.normpath(strategy_dir)
    candidate = text if path_module.isabs(text) else path_module.join(norm_strategy, text)
    candidate = path_module.normpath(candidate)
    normcase_strategy = path_module.normcase(norm_strategy)
    normcase_candidate = path_module.normcase(candidate)
    try:
        common = path_module.commonpath([normcase_candidate, normcase_strategy])
    except ValueError:
        raise_error("path_escape")
    if common != normcase_strategy or normcase_candidate == normcase_strategy:
        raise_error("path_escape")
    return candidate


def _mapping(value: Any, fields: frozenset, required: frozenset) -> Dict[str, Any]:
    if type(value) is not dict:
        raise_error("invalid_schema")
    keys = set(value)
    if not keys.issubset(fields):
        raise_error("unknown_field")
    if not required.issubset(keys):
        raise_error("missing_field")
    return value


def _args(value: Any) -> Tuple[str, ...]:
    if type(value) is not list:
        raise_error("invalid_args")
    if len(value) > MAX_ARGS:
        raise_error("invalid_args")
    result = []
    for item in value:
        result.append(
            bounded_text(item, code="invalid_args", max_length=256, max_bytes=512, allow_empty=True)
        )
    return tuple(result)


def _env_allow(value: Any) -> Tuple[str, ...]:
    if type(value) is not list:
        raise_error("invalid_env_allow")
    if len(value) > MAX_ENV_ALLOW:
        raise_error("invalid_env_allow")
    return tuple(env_name(item) for item in value)


def _parse_stop(value: Any, access: AccessMode) -> StopConfig:
    allowed = _STOP_DIRECT_FIELDS | _STOP_GATEWAY_FIELDS
    required = _STOP_DIRECT_FIELDS if access is AccessMode.DIRECT else _STOP_GATEWAY_FIELDS
    raw = _mapping(value, allowed, required)
    if access is AccessMode.DIRECT and "drain_timeout_s" in raw:
        raise_error("unexpected_drain_timeout")
    return StopConfig(
        graceful_timeout_s=positive_timeout(raw["graceful_timeout_s"]),
        kill_timeout_s=positive_timeout(raw["kill_timeout_s"]),
        drain_timeout_s=(
            None
            if access is AccessMode.DIRECT
            else positive_timeout(raw["drain_timeout_s"])
        ),
    )


def _parse_restart(value: Any) -> RestartConfig:
    if value is None:
        return RestartConfig()
    if type(value) is not dict:
        raise_error("invalid_restart_policy")
    if "policy" not in value:
        raise_error("missing_field")
    if set(value) != {"policy"}:
        raise_error("unexpected_restart_parameter")
    policy = value["policy"]
    if type(policy) is not str:
        raise_error("invalid_restart_policy")
    return RestartConfig(policy=policy)


def _parse_unit(value: Any, base_dir: str) -> UnitConfig:
    raw = _mapping(value, _UNIT_FIELDS, _UNIT_REQUIRED)
    name = bounded_text(raw["name"], code="invalid_name", max_length=64, max_bytes=128)
    if _UNIT_NAME.fullmatch(name) is None:
        raise_error("invalid_name")
    kind_value = raw["kind"]
    if type(kind_value) is not str:
        raise_error("invalid_unit_kind")
    if kind_value == UnitKind.STRATEGY.value:
        kind = UnitKind.STRATEGY
    elif kind_value in _SERVICE_KINDS:
        raise_error("unit_kind_unsupported")
    else:
        raise_error("invalid_unit_kind")

    strategy_dir = _resolve_relative(raw["dir"], base_dir)
    entry = _resolve_entry(raw["entry"], strategy_dir)

    interpreter = bounded_text(raw["python"], code="invalid_interpreter", max_length=4096, max_bytes=8192)
    if not os.path.isabs(interpreter):
        raise_error("invalid_interpreter")

    access_value = raw["access"]
    if type(access_value) is not str:
        raise_error("invalid_access")
    try:
        access = AccessMode(access_value)
    except ValueError:
        raise_error("invalid_access")

    gateway = None
    if "gateway" in raw:
        if access is AccessMode.DIRECT:
            raise_error("gateway_section_not_allowed")
        gateway_raw = raw["gateway"]
        if type(gateway_raw) is not dict or set(gateway_raw) != {"account_dir"}:
            raise_error("gateway_section_invalid")
        gateway = GatewayConfig(
            account_dir=_resolve_relative(
                gateway_raw["account_dir"], base_dir, code="gateway_section_invalid"
            )
        )
    elif access is AccessMode.GATEWAY:
        raise_error("gateway_section_required")

    stop = _parse_stop(raw["stop"], access)
    restart = _parse_restart(raw.get("restart"))

    env_file = raw.get("env_file")
    if env_file is not None:
        env_file = _resolve_relative(env_file, base_dir)
    env_allow = _env_allow(raw.get("env_allow", []))

    if access is AccessMode.GATEWAY and (env_file is not None or env_allow):
        raise_error("gateway_credentials_not_allowed")

    return UnitConfig(
        name=name,
        kind=kind,
        strategy_dir=strategy_dir,
        entry=entry,
        interpreter=interpreter,
        args=_args(raw.get("args", [])),
        access=access,
        heartbeat_interval_s=positive_timeout(raw["heartbeat_interval_s"]),
        start_timeout_s=positive_timeout(raw["start_timeout_s"]),
        stop=stop,
        restart=restart,
        env_file=env_file,
        env_allow=env_allow,
        gateway=gateway,
    )


def _parse_operators(value: Any) -> Tuple[OperatorConfig, ...]:
    if type(value) is not list:
        raise_error("invalid_operator")
    if len(value) > MAX_OPERATORS:
        raise_error("invalid_operator")
    result = []
    names = set()
    for item in value:
        raw = _mapping(item, _OPERATOR_FIELDS, _OPERATOR_FIELDS)
        name = bounded_text(raw["name"], code="invalid_operator", max_length=64, max_bytes=128)
        if name in names:
            raise_error("duplicate_operator")
        names.add(name)
        role_value = raw["role"]
        if type(role_value) is not str:
            raise_error("invalid_role")
        try:
            role = OperatorRole(role_value)
        except ValueError:
            raise_error("invalid_role")
        scopes = raw["units"]
        if type(scopes) is not list or len(scopes) > MAX_UNITS:
            raise_error("invalid_operator")
        scope_items = []
        for scope in scopes:
            scope_items.append(
                bounded_text(scope, code="invalid_operator", max_length=64, max_bytes=128)
            )
        result.append(OperatorConfig(name=name, role=role, units=tuple(scope_items)))
    return tuple(result)


def _fs_path_text(value: Any, *, code: str = "invalid_path") -> str:
    try:
        raw = os.fspath(value)
    except TypeError:
        raise RuntimeContractError(code) from None
    return bounded_text(raw, code=code, max_length=4096, max_bytes=8192)


def parse_runtime_config(
    source: Union[str, bytes], *, base_dir: Any
) -> ValidatedRuntimeConfig:
    """Parse one runtime configuration document without I/O beyond the input."""
    base = os.path.abspath(_fs_path_text(base_dir))

    try:
        text = _input_text(source, max_bytes=MAX_RUNTIME_CONFIG_BYTES)
    except RunConfigError as exc:
        raise RuntimeContractError(exc.code) from None
    try:
        _scan_yaml_features(text)
        raw = _load_yaml(text)
    except _LoaderFault as fault:
        raise RuntimeContractError(fault.code) from None

    if type(raw) is not dict:
        raise_error("invalid_schema")
    if "schema" not in raw:
        if "schema_version" in raw:
            raise_error("not_runtime_config")
        raise_error("missing_field")
    schema = raw["schema"]
    if type(schema) is not str or schema != RUNTIME_CONFIG_SCHEMA:
        raise_error("unsupported_schema_version")

    raw = _mapping(raw, _TOP_LEVEL_FIELDS, _TOP_LEVEL_FIELDS)

    api_raw = _mapping(raw["api"], _API_FIELDS, _API_FIELDS)
    transport = api_raw["transport"]
    if type(transport) is not str:
        raise_error("invalid_transport")
    api = ApiConfig(
        transport=transport,
        bind=api_raw["bind"],
        port=api_raw["port"],
        identity_mechanism=api_raw["identity_mechanism"],
    )

    operators = _parse_operators(raw["operators"])
    monitor_raw = _mapping(raw["monitor_events"], frozenset({"enabled"}), frozenset({"enabled"}))
    monitor_events = MonitorEventsConfig(enabled=monitor_raw["enabled"])

    units_raw = raw["units"]
    if type(units_raw) is not list:
        raise_error("invalid_schema")
    if len(units_raw) > MAX_UNITS:
        raise_error("invalid_schema")
    units = tuple(_parse_unit(item, base) for item in units_raw)

    return ValidatedRuntimeConfig(
        schema=RUNTIME_CONFIG_SCHEMA,
        home=_resolve_relative(raw["home"], base),
        api=api,
        operators=operators,
        monitor_events=monitor_events,
        units=units,
    )


def parse_runtime_config_file(path: Any) -> ValidatedRuntimeConfig:
    config_path = Path(_fs_path_text(path))
    try:
        with config_path.open("rb") as handle:
            data = handle.read(MAX_RUNTIME_CONFIG_BYTES + 1)
    except FileNotFoundError:
        raise_error("config_not_found")
    except OSError:
        raise_error("config_unreadable")
    if len(data) > MAX_RUNTIME_CONFIG_BYTES:
        raise_error("input_too_large")
    return parse_runtime_config(data, base_dir=config_path.parent)


def decision_blockers(config: ValidatedRuntimeConfig) -> Tuple[str, ...]:
    """Return the finite list of still-open D66 decisions for this document."""
    if type(config) is not ValidatedRuntimeConfig:
        raise_error("invalid_schema")
    blockers = set()
    # D66-03 (approved 2026-11-16) fixes the control transport to loopback
    # HTTP/JSON; D66-14's three-tier per-unit roles are also adopted, so the
    # operator model is no longer an open decision.
    if config.api.transport not in SUPPORTED_CONTROL_TRANSPORTS:
        blockers.add("control_transport_decision_pending")
    if config.api.identity_mechanism not in SUPPORTED_IDENTITY_MECHANISMS:
        blockers.add("identity_mechanism_decision_pending")
    for unit in config.units:
        if unit.env_file is not None or unit.env_allow:
            blockers.add("credential_channel_decision_pending")
        if unit.access is AccessMode.GATEWAY:
            blockers.add("gateway_control_port_decision_pending")
    return tuple(sorted(blockers))


def require_decisions_resolved(config: ValidatedRuntimeConfig) -> None:
    """Fail closed while any control-plane decision remains open.

    Process supervision itself does not need these decisions; the local
    control service does.  ``66.05`` therefore never calls this function.
    """
    blockers = decision_blockers(config)
    if blockers:
        raise RuntimeContractError(blockers[0], blockers=blockers)
