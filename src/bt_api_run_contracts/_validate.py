"""Shared bounded-value validation for the runtime supervision contract."""

from __future__ import annotations

import math
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
from unicodedata import category as _unicode_category

from .errors import RuntimeContractError


MAX_TEXT_LENGTH = 256
MAX_TEXT_BYTES = 1024
MAX_JSON_DEPTH = 4
MAX_JSON_ITEMS = 256
MAX_JSON_STRING = 512
MAX_INTEGER = 2 ** 63 - 1

_TOKEN = re.compile(r"^[a-z][a-z0-9_:-]{0,63}$")
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_UTC_DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}")
_SECRET_SEPARATOR = re.compile(r"[-.\s]+")
_SECRET_MARKERS = (
    "password",
    "passwd",
    "passphrase",
    "secret",
    "token",
    "credential",
    "authorization",
    "api_key",
    "apikey",
    "private_key",
    "privatekey",
)


def raise_error(code: str) -> None:
    raise RuntimeContractError(code)


def bounded_text(
    value: Any,
    *,
    code: str = "invalid_type",
    allow_empty: bool = False,
    max_length: int = MAX_TEXT_LENGTH,
    max_bytes: int = MAX_TEXT_BYTES,
) -> str:
    if type(value) is not str:
        raise_error(code)
    if not value:
        if allow_empty:
            return value
        raise_error("empty_value")
    if len(value) > max_length:
        raise_error(code)
    try:
        encoded = value.encode("utf-8", "strict")
    except UnicodeEncodeError:
        raise RuntimeContractError(code) from None
    if len(encoded) > max_bytes:
        raise_error(code)
    if any(_unicode_category(char) == "Cc" for char in value):
        raise_error(code)
    return value


def token(value: Any, *, code: str = "invalid_name") -> str:
    value = bounded_text(value, code=code)
    if _TOKEN.fullmatch(value) is None:
        raise_error(code)
    return value


def env_name(value: Any) -> str:
    value = bounded_text(value, code="invalid_env_allow")
    if _ENV_NAME.fullmatch(value) is None:
        raise_error("invalid_env_allow")
    return value


def utc_text(value: Any, *, code: str = "invalid_type") -> str:
    value = bounded_text(value, code=code, max_length=64, max_bytes=64)
    if _UTC_DATE_PREFIX.match(value) is None:
        raise_error(code)
    text = value[:-1] + "+00:00" if value[-1] in ("Z", "z") else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise_error(code)
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise_error(code)
    return value


def canonical_uuid(value: Any, *, require_v4: bool = False) -> str:
    if type(value) is not str:
        raise_error("invalid_command_id")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        raise RuntimeContractError("invalid_command_id") from None
    if require_v4 and parsed.version != 4:
        raise_error("invalid_command_id")
    return str(parsed)


def is_uuid4(value: Any) -> bool:
    if type(value) is not str:
        return False
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError):
        return False
    return parsed.version == 4


def finite_number(value: Any, *, code: str = "invalid_type") -> float:
    if type(value) is bool or type(value) not in (int, float):
        raise_error(code)
    try:
        number = float(value)
    except OverflowError:
        raise RuntimeContractError(code) from None
    if not math.isfinite(number):
        raise_error(code)
    return number


def positive_timeout(value: Any) -> float:
    number = finite_number(value, code="invalid_timeout")
    if number <= 0.0 or number > 86400.0:
        raise_error("invalid_timeout")
    return number


def _contains_secret_marker(name: str) -> bool:
    lowered = name.lower()
    normalized = _SECRET_SEPARATOR.sub("_", lowered)
    return any(marker in lowered or marker in normalized for marker in _SECRET_MARKERS)


def check_json_value(value: Any, depth: int = 0, budget: Optional[list] = None) -> Any:
    """Return a JSON-safe pure-data copy or raise ``value_not_json_safe``."""
    if budget is None:
        budget = [0]
    budget[0] += 1
    if budget[0] > MAX_JSON_ITEMS:
        raise_error("value_not_json_safe")
    if value is None or type(value) is bool:
        return value
    if type(value) is int:
        if abs(value) > MAX_INTEGER:
            raise_error("value_not_json_safe")
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise_error("value_not_json_safe")
        return value
    if type(value) is str:
        if not value:
            return value
        if len(value) > MAX_JSON_STRING:
            raise_error("value_not_json_safe")
        try:
            value.encode("utf-8", "strict")
        except UnicodeEncodeError:
            raise_error("value_not_json_safe")
        if any(_unicode_category(char) == "Cc" for char in value):
            raise_error("value_not_json_safe")
        return value
    if depth >= MAX_JSON_DEPTH:
        raise_error("value_not_json_safe")
    if type(value) in (list, tuple):
        return [check_json_value(item, depth + 1, budget) for item in value]
    if type(value) is dict:
        result: Dict[str, Any] = {}
        for key, item in value.items():
            if type(key) is not str:
                raise_error("value_not_json_safe")
            bounded_text(key, code="value_not_json_safe", max_length=128, max_bytes=256)
            if _contains_secret_marker(key):
                raise_error("secret_field_rejected")
            result[key] = check_json_value(item, depth + 1, budget)
        return result
    raise_error("value_not_json_safe")


@dataclass(frozen=True, eq=False)
class _FrozenJsonList:
    __slots__ = ("items",)
    items: Tuple[Any, ...]

    def __eq__(self, other: object) -> bool:
        return _same_json_value(self, other)


@dataclass(frozen=True, eq=False)
class _FrozenJsonDict:
    __slots__ = ("items",)
    items: Tuple[Tuple[str, Any], ...]

    def __eq__(self, other: object) -> bool:
        return _same_json_value(self, other)


def _same_json_value(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if type(left) is _FrozenJsonList:
        return len(left.items) == len(right.items) and all(
            _same_json_value(left_item, right_item)
            for left_item, right_item in zip(left.items, right.items)
        )
    if type(left) is _FrozenJsonDict:
        return len(left.items) == len(right.items) and all(
            left_key == right_key and _same_json_value(left_item, right_item)
            for (left_key, left_item), (right_key, right_item) in zip(
                left.items, right.items
            )
        )
    if type(left) is float:
        return left.hex() == right.hex()
    return left == right


def _freeze_json_value(value: Any, depth: int, budget: list) -> Any:
    budget[0] += 1
    if budget[0] > MAX_JSON_ITEMS:
        raise_error("value_not_json_safe")
    if value is None or type(value) is bool:
        return value
    if type(value) is int:
        if abs(value) > MAX_INTEGER:
            raise_error("value_not_json_safe")
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise_error("value_not_json_safe")
        return value
    if type(value) is str:
        if not value:
            return value
        if len(value) > MAX_JSON_STRING:
            raise_error("value_not_json_safe")
        try:
            value.encode("utf-8", "strict")
        except UnicodeEncodeError:
            raise_error("value_not_json_safe")
        if any(_unicode_category(char) == "Cc" for char in value):
            raise_error("value_not_json_safe")
        return value
    if depth >= MAX_JSON_DEPTH:
        raise_error("value_not_json_safe")
    if type(value) in (list, tuple):
        return _FrozenJsonList(
            tuple(_freeze_json_value(item, depth + 1, budget) for item in value)
        )
    if type(value) is dict:
        entries = []
        for key, item in value.items():
            if type(key) is not str:
                raise_error("value_not_json_safe")
            bounded_text(key, code="value_not_json_safe", max_length=128, max_bytes=256)
            if _contains_secret_marker(key):
                raise_error("secret_field_rejected")
            entries.append((key, _freeze_json_value(item, depth + 1, budget)))
        return _FrozenJsonDict(tuple(sorted(entries)))
    raise_error("value_not_json_safe")


def _thaw_json_value(value: Any) -> Any:
    if type(value) is _FrozenJsonList:
        return [_thaw_json_value(item) for item in value.items]
    if type(value) is _FrozenJsonDict:
        return {key: _thaw_json_value(item) for key, item in value.items}
    return value


def json_mapping(value: Any, *, code: str = "invalid_parameter", max_items: int = 64) -> Tuple:
    """Validate a bounded mapping and return its sorted item tuple."""
    if type(value) is not dict:
        raise_error(code)
    if len(value) > max_items:
        raise_error(code)
    budget = [0]
    items = []
    for key, item in value.items():
        if type(key) is not str:
            raise_error(code)
        bounded_text(key, code=code, max_length=128, max_bytes=256)
        if _contains_secret_marker(key):
            raise_error("secret_field_rejected")
        items.append((key, check_json_value(item, 0, budget)))
    return tuple(sorted(items))


def freeze_json_mapping(
    value: Any, *, code: str = "invalid_parameter", max_items: int = 64
) -> _FrozenJsonDict:
    if type(value) is not dict:
        raise_error(code)
    if len(value) > max_items:
        raise_error(code)
    budget = [0]
    entries = []
    for key, item in value.items():
        if type(key) is not str:
            raise_error(code)
        bounded_text(key, code=code, max_length=128, max_bytes=256)
        if _contains_secret_marker(key):
            raise_error("secret_field_rejected")
        entries.append((key, _freeze_json_value(item, 0, budget)))
    return _FrozenJsonDict(tuple(sorted(entries)))


def thaw_json_mapping(value: Any) -> Dict[str, Any]:
    if type(value) is _FrozenJsonDict:
        return {key: _thaw_json_value(item) for key, item in value.items}
    return dict(value)
