"""Read-only strategy identity data and reader protocol.

Iteration 77: this module was migrated out of
``bt_api_runtime.supervision.identity``. ``PRESENT`` is a reader's observation;
the contract itself proves no account, session or permission.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol

from ._validate import bounded_text, raise_error
from .states import IdentityState


@dataclass(frozen=True, repr=False)
class UnitIdentity:
    strategy_uuid: str
    hostname: str
    strategy_dir: str
    account_hash: Optional[str] = None

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("UnitIdentity cannot be subclassed")

    def __post_init__(self) -> None:
        bounded_text(self.strategy_uuid, code="invalid_type", max_length=128, max_bytes=256)
        bounded_text(self.hostname, code="invalid_type", max_length=256, max_bytes=512)
        bounded_text(self.strategy_dir, code="invalid_path", max_length=4096, max_bytes=8192)
        if self.account_hash is not None:
            bounded_text(self.account_hash, code="invalid_type", max_length=256, max_bytes=512)

    def __repr__(self) -> str:
        return "UnitIdentity(strategy_uuid={!r})".format(self.strategy_uuid)


@dataclass(frozen=True, repr=False)
class IdentityRead:
    state: IdentityState
    identity: Optional[UnitIdentity] = None
    code: str = "identity_unavailable"

    def __init_subclass__(cls, **kwargs: object) -> None:
        raise TypeError("IdentityRead cannot be subclassed")

    def __post_init__(self) -> None:
        if type(self.state) is not IdentityState:
            raise_error("invalid_type")
        if self.identity is not None and type(self.identity) is not UnitIdentity:
            raise_error("invalid_type")
        bounded_text(self.code, code="invalid_type", allow_empty=True, max_length=128, max_bytes=256)

    @property
    def present(self) -> bool:
        return self.state is IdentityState.PRESENT and self.identity is not None

    def __repr__(self) -> str:
        return "IdentityRead(state={!r}, code={!r})".format(self.state, self.code)


class IdentityReader(Protocol):
    def read(self, strategy_dir: str) -> IdentityRead:
        ...


__all__ = ["IdentityRead", "IdentityReader", "UnitIdentity"]
