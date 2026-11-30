"""Identity contracts stay independent of framework and runtime implementations."""

import os
from pathlib import Path
import subprocess
import sys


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
    env = dict(os.environ, PYTHONPATH=str(root / "src"))
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=root, env=env, capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr
