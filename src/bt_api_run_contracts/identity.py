"""Read-only strategy identity data and reader protocol.

Iteration 77: this module was migrated out of
``bt_api_runtime.supervision.identity``. ``PRESENT`` is a reader's observation;
the contract itself proves no account, session or permission.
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


__all__ = ["IdentityRead", "IdentityReader", "UnitIdentity"]
