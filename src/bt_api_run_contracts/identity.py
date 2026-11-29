"""Read-only strategy identity contract and the optional Backtrader adapter.

Iteration 77: this module was migrated out of
``bt_api_runtime.supervision.identity`` so the DTOs and the reader share one
owner. ``PRESENT`` proves only that a well-formed local identity file was read;
it never proves an account, session or permission.

``BacktraderIdentityReader`` imports Backtrader lazily inside ``read()`` and is
therefore an optional integration adapter, not a package dependency. Installing
``bt-api-run-contracts`` alone must not require Backtrader.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol

from .states import IdentityState


@dataclass(frozen=True, repr=False)
class UnitIdentity:
    strategy_uuid: str
    hostname: str
    strategy_dir: str
    account_hash: Optional[str] = None

    def __repr__(self) -> str:
        return "UnitIdentity(strategy_uuid={!r})".format(self.strategy_uuid)


@dataclass(frozen=True, repr=False)
class IdentityRead:
    state: IdentityState
    identity: Optional[UnitIdentity] = None
    code: str = "identity_unavailable"

    @property
    def present(self) -> bool:
        return self.state is IdentityState.PRESENT and self.identity is not None


class IdentityReader(Protocol):
    def read(self, strategy_dir: str) -> IdentityRead:
        ...


class BacktraderIdentityReader:
    """Use only the framework's read-only identity API (INV66-03)."""

    def read(self, strategy_dir: str) -> IdentityRead:
        try:
            from backtrader import read_strategy_identity
        except Exception:  # noqa: BLE001 - optional framework import
            return IdentityRead(IdentityState.UNKNOWN, code="identity_unavailable")
        try:
            result = read_strategy_identity(strategy_dir)
            state = IdentityState(result.state)
        except Exception:  # noqa: BLE001 - framework port must be fail-closed
            return IdentityRead(IdentityState.UNKNOWN, code="identity_unavailable")
        identity = None
        if result.identity is not None:
            identity = UnitIdentity(
                strategy_uuid=result.identity.strategy_uuid,
                hostname=result.identity.hostname,
                strategy_dir=result.identity.strategy_dir,
                account_hash=result.identity.account_hash,
            )
        return IdentityRead(state, identity=identity, code=result.code)


__all__ = ["BacktraderIdentityReader", "IdentityRead", "IdentityReader", "UnitIdentity"]
