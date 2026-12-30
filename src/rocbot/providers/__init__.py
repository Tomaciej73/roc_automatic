from dataclasses import dataclass
from typing import Protocol

from rocbot.models import Offer, Snapshot


@dataclass(frozen=True)
class Pending:
    proof: dict


class GameProvider(Protocol):
    capabilities: frozenset[str]

    async def sync(self) -> dict | Snapshot: ...
    async def execute(self, offer: Offer) -> dict | Pending: ...
    async def reconcile(self, request_id: str, **kwargs) -> dict | None: ...
    async def close(self) -> None: ...
