"""Identity contracts stay independent of framework and runtime implementations."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from bt_api_run_contracts import (
    IdentityRead,
    IdentityState,
    RuntimeContractError,
    UnitIdentity,
)


def test_identity_contract_imports_without_framework_or_runtime():
    root = Path(__file__).resolve().parents[1]
    code = """
import importlib.abc
import sys
class BlockImplementations(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'backtrader' or fullname.startswith('backtrader.') or fullname == 'bt_api_runtime' or fullname.startswith('bt_api_runtime.'):
            raise AssertionError('unexpected implementation import: ' + fullname)
sys.meta_path.insert(0, BlockImplementations())
import bt_api_run_contracts as contract
from bt_api_run_contracts.identity import IdentityRead, IdentityReader, UnitIdentity
assert contract.IdentityRead is IdentityRead
assert contract.IdentityReader is IdentityReader
assert contract.UnitIdentity is UnitIdentity
assert not hasattr(contract, 'BacktraderIdentityReader')
assert not hasattr(sys.modules['bt_api_run_contracts.identity'], 'BacktraderIdentityReader')
assert IdentityRead(contract.IdentityState.UNKNOWN).present is False
"""
    env = dict(os.environ)
    src_dir = root / "src"
    if src_dir.is_dir():
        existing = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = (
            f"{src_dir}{os.pathsep}{existing}" if existing else str(src_dir)
        )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=root, env=env, capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_identity_dtos_validate_fields_and_redact_sensitive_attributes():
    ident = UnitIdentity(
        strategy_uuid="550e8400-e29b-41d4-a716-446655440000",
        hostname="prod-host-01",
        strategy_dir="/srv/strategies/alpha",
        account_hash="sha256:private_account_digest",
    )
    assert "private_account_digest" not in repr(ident)
    assert "/srv/strategies/alpha" not in repr(ident)

    present_read = IdentityRead(IdentityState.PRESENT, identity=ident, code="adopted")
    assert present_read.present is True
    assert "private_account_digest" not in repr(present_read)
    assert IdentityRead(IdentityState.PRESENT, identity=None).present is False

    for bad_identity_args in (
        (123, "host", "/dir"),
        ("uuid", "host\nname", "/dir"),
        ("uuid", "host", ""),
        ("uuid", "host", "/dir", 999),
    ):
        with pytest.raises(RuntimeContractError):
            UnitIdentity(*bad_identity_args)  # type: ignore[arg-type]

    for bad_read_args in (
        ("present", ident, "ok"),
        (IdentityState.PRESENT, "not-an-identity", "ok"),
        (IdentityState.UNKNOWN, None, 123),
    ):
        with pytest.raises(RuntimeContractError):
            IdentityRead(*bad_read_args)  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        type("SubIdentity", (UnitIdentity,), {})
    with pytest.raises(TypeError):
        type("SubRead", (IdentityRead,), {})
