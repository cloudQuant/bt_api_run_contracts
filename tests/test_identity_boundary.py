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


def test_verify_package_record_integrity_and_backend_guard(tmp_path, monkeypatch):
    import importlib.util
    import zipfile

    script_path = Path(__file__).resolve().parents[1] / "scripts" / "verify_package.py"
    if not script_path.is_file():
        pytest.skip("scripts/verify_package.py is only present in repository checkout")

    spec = importlib.util.spec_from_file_location("verify_package", script_path)
    assert spec is not None and spec.loader is not None
    verify_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verify_mod)

    src_copy = verify_mod._clean_source_copy(tmp_path)
    wheel_dir = tmp_path / "wheels"
    wheel_dir.mkdir()
    wheel_path = verify_mod._build_purelib_wheel_stdlib(src_copy, wheel_dir)
    verify_mod._verify_wheel_archive(wheel_path)

    tampered_wheel = tmp_path / "tampered.whl"
    with zipfile.ZipFile(wheel_path) as zin, zipfile.ZipFile(tampered_wheel, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "bt_api_run_contracts/__init__.py":
                data = data + b"\n# tampered\n"
            zout.writestr(item.filename, data)
    with pytest.raises(SystemExit):
        verify_mod._verify_wheel_archive(tampered_wheel)

    monkeypatch.setattr(verify_mod, "_run", lambda *args, **kwargs: None)
    monkeypatch.setattr(verify_mod, "_setuptools_backend_ready", lambda *args, **kwargs: False)
    with pytest.raises(SystemExit):
        verify_mod.main(["--require-setuptools-backend"])


def test_ci_workflow_enforces_least_privilege_timeout_concurrency_and_pep517_backend():
    import yaml

    workflow_path = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"
    if not workflow_path.is_file():
        pytest.skip(".github/workflows/ci.yml is only present in repository checkout")

    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))
    assert workflow["permissions"] == {"contents": "read"}
    assert "group" in workflow["concurrency"]
    assert "cancel-in-progress" in workflow["concurrency"]

    verify_job = workflow["jobs"]["verify"]
    assert verify_job["timeout-minutes"] == 15
    assert verify_job["defaults"]["run"]["shell"] == "bash"
    run_commands = [step["run"] for step in verify_job["steps"] if "run" in step]
    assert any('"wheel"' in cmd for cmd in run_commands)
    assert any("--require-setuptools-backend" in cmd for cmd in run_commands)
