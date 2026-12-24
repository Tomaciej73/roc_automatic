"""Internal models. Unknown game data stays None. Offers and receipts are test contracts only."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rocbot.config import ID, Amount, CityName

type Moment = Annotated[int, Field(gt=0, lt=253402300800)]
type Goods = dict[ID, Amount]
type Action = Literal[
    "collect", "produce", "build", "upgrade", "research", "train", "battle", "reward", "bonus"
]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Building(Model):
    uid: ID
    name: ID
    level: Amount
    x: Amount
    y: Amount
    culture: Amount
    turned: bool = False
    width: Amount | None = None
    height: Amount | None = None
    full_at: Amount | None = None
    swappable: bool = False


class Production(Model):
    uid: ID
    name: ID
    end: Moment
    workers: Amount


class Offer(Model):
    request_id: ID
    operation: Action
    target: ID
    cost: Goods
    workers: Amount
    uid: ID | None = None
    duration: Annotated[int, Field(gt=0, le=31536000)] | None = None
    level: Amount | None = None
    quantity: Annotated[int, Field(gt=0, le=2**31 - 1)] | None = None
    premium: bool
    purchase: bool

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.operation in ("produce", "collect", "upgrade", "train") and not self.uid:
            raise ValueError("building required")
        if (
            self.operation in ("produce", "upgrade", "build", "train", "research")
            and self.duration is None
        ):
            raise ValueError("duration required")
        if self.operation in ("build", "upgrade") and not self.level:
            raise ValueError("level required")
        if self.operation == "train" and not self.quantity:
            raise ValueError("quantity required")
        return self


class Snapshot(Model):
    city: CityName
    buildings: list[Building] = Field(min_length=1, max_length=10000)
    resources: Goods | None = None
    workers: Amount | None = None
    worker_available_at: Moment | None = None
    production: list[Production] | None = None
    offers: list[Offer] = []

    @model_validator(mode="after")
    def references(self) -> Self:
        by_id = {b.uid: b for b in self.buildings}
        if len(by_id) != len(self.buildings) or len({o.request_id for o in self.offers}) != len(
            self.offers
        ):
            raise ValueError("duplicate id")
        for p in self.production or []:
            if p.uid not in by_id:
                raise ValueError("production building")
        for o in self.offers:
            if o.uid is not None and o.uid not in by_id:
                raise ValueError("unknown building")
            if o.operation == "upgrade" and o.level <= by_id[o.uid].level:
                raise ValueError("invalid level")
        return self


class Receipt(Model):
    request_id: ID
    operation: Action
    outcome: Literal["confirmed", "rejected", "expired", "already_used"]
    gained: Goods | None = None
    end: Moment | None = None
    battle: Literal["won", "lost", "draw"] | None = None
    losses: Amount | None = None

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.outcome in ("expired", "already_used") and self.operation != "bonus":
            raise ValueError("invalid outcome")
        if self.outcome == "confirmed":
            if self.operation in ("collect", "reward", "battle", "bonus") and self.gained is None:
                raise ValueError("missing gain")
            if (
                self.operation in ("produce", "upgrade", "build", "train", "research")
                and self.end is None
            ):
                raise ValueError("missing end")
            if self.operation == "battle" and (self.battle is None or self.losses is None):
                raise ValueError("missing battle")
        return self
