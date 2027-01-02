"""Wewnętrzne modele danych. None oznacza brak danych. Oferta jest tylko zamiarem do czasu weryfikacji wyniku."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rocbot.config import ID, Amount, CityName, Issue

type Moment = Annotated[int, Field(gt=0, lt=253402300800)]
type Goods = dict[ID, Amount]
type Action = Literal[
    "collect",
    "collect_wonder",
    "collect_sale",
    "collect_units",
    "finish_upgrade",
    "produce",
    "build",
    "upgrade",
    "research",
    "train",
    "battle",
    "reward",
    "collect_task",
    "invest",
    "contribute",
    "unlock",
    "spawn_incident",
    "solve_incident",
    "collect_incident",
    "bonus",
    "sell",
    "buy",
    "alliance",
]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Recipe(Model):
    name: ID
    target: ID
    duration: int = Field(gt=0, le=31536000)
    workers: int = Field(ge=0, le=1000000)
    quantity: int = Field(gt=0, le=2**31 - 1)
    cost: Goods | None = None
    unit: ID | None = None


class Upgrade(Model):
    """Ulepszenie z katalogu. Brak kosztu oznacza, że bot nie może go rozpocząć."""

    to: ID
    duration: Annotated[int, Field(gt=0, le=31536000)] | None = None
    workers: Amount = 0
    cost: Goods | None = None
    research: list[ID] = []
    goods: list[ID] = []


class Research(Model):
    """Badanie z kosztem z katalogu. points to wpłacone punkty, a step to liczba kroków do niego."""

    name: ID
    cost: Goods
    points: Amount = 0
    step: Amount = 1
    # Regiony mapy kampanii, które trzeba zdobyć przed odblokowaniem.
    regions: list[ID] = []


class Wonder(Model):
    """Własny cud świata: skrzynie na punkty badań na obecnym poziomie."""

    name: ID
    level: Amount
    crate: ID
    price: int = Field(gt=0)
    paid: Amount
    left: Amount


class Incident(Model):
    serial: Amount
    name: ID
    state: Literal[0, 1, 2]
    spawned: Moment | None = None
    started: Moment | None = None
    gone: Moment | None = None
    duration: Amount | None = None
    workers: Amount = 0


class Building(Model):
    uid: ID
    name: ID
    level: Amount | None
    x: Amount
    y: Amount
    culture: Amount
    turned: bool = False
    width: Amount | None = None
    height: Amount | None = None
    full_at: Amount | None = None
    swappable: bool = False

    thresholds: list[Amount] = Field(default_factory=list, max_length=3)
    bonus: Amount | None = None
    slots: Amount | None = None
    # Czasowa dekoracja (customization), a nie skórka. Nazwa zostaje ze względu na zapisane stany.
    skin: ID | None = None
    upgrading: bool = False
    upgrade_start: Moment | None = None
    upgrade_end: Moment | None = None
    upgrade_recipe: ID | None = None
    upgrade: Upgrade | None = None
    upgrade_serial: Amount | None = None
    emission: Amount | None = None
    radius: Amount | None = None
    recipes: list[Recipe] = []
    recipe_issue: bool = False


class Area(Model):
    x: Amount
    y: Amount
    width: int = Field(gt=0, le=128)
    height: int = Field(gt=0, le=128)


class Production(Model):
    uid: ID
    name: ID
    end: Moment | None
    workers: Amount | None
    start: Moment | None = None
    duration: Amount | None = None
    serial: Amount | None = None
    position: Amount = 0
    ready: bool | None = None
    recipe: ID | None = None
    quantity: Amount | None = None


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
    batch: list[ID] = []
    recipe: ID | None = None
    output: Goods = {}
    training_sizes: list[Amount] = []
    # Ile takich samych zleceń wstawić do kolejki jednym żądaniem.
    copies: Annotated[int, Field(ge=1, le=100)] = 1
    available_at: Moment | None = None
    expires_at: Moment | None = None
    technology: ID | None = None
    site: Area | None = None
    battle_type: Literal["pve", "encounters", "treasure", "event"] | None = None
    commander: ID | None = None
    attempts: Amount | None = None
    max_losses: Amount | None = None
    trade_type: Literal["accept", "create"] | None = None
    limit: Amount | None = None

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.operation in ("produce", "collect", "upgrade", "train") and not self.uid:
            raise Issue("brak identyfikatora budynku")
        if (
            self.operation in ("produce", "upgrade", "build", "train", "research")
            and self.duration is None
        ):
            raise Issue("brak czasu trwania")
        if self.operation in ("build", "upgrade") and not self.level:
            raise Issue("brak poziomu budynku")
        if self.operation == "train" and not self.quantity:
            raise Issue("brak liczby jednostek")
        return self


class Snapshot(Model):
    city: CityName
    buildings: list[Building] = Field(min_length=1, max_length=10000)
    resources: Goods | None = None
    workers: Amount | None = None
    worker_available_at: Moment | None = None
    production: list[Production] | None = None
    assignments: dict[ID, Amount] | None = None
    total_workers: Amount | None = None
    worker_rows: Amount | None = None
    separate_workers: Amount | None = None
    incident_workers: Amount = 0
    wonder_workers: Amount = 0
    away_workers: Amount = 0
    worker_issue: ID | None = None
    worker_fields: list[Amount] = []
    push_rows: Amount | None = None
    expansions: list[Area] | None = None
    technologies: dict[ID, Amount] | None = None
    investments: dict[ID, Goods] | None = None
    campaign: dict[ID, Amount] | None = None
    units: Goods | None = None
    training: Goods | None = None
    commanders: list[ID] | None = None
    quests: dict[ID, Amount] | None = None
    alliance: list[ID] | None = None
    events: dict[ID, Moment] | None = None
    alliance_city: ID | None = None
    quest_progress: dict[ID, Amount] | None = None
    trade_slots: Amount | None = None
    trade_free: Amount | None = None
    trade_accepted: Amount | None = None
    # Towary, które gra pozwala kupić od innych graczy.
    tradable: list[ID] = []
    worker_releases: dict[ID, Moment] | None = None
    era: ID | None = None
    unlocked_goods: list[ID] = []
    # Zadania dzienne z osiągniętym celem. None oznacza brak listy lub katalogu.
    tasks_ready: dict[ID, Goods] | None = None
    daily_id: Amount | None = None
    daily_index: Amount | None = None
    daily_time: Moment | None = None
    daily_next: Moment | None = None
    wonder: Production | None = None
    incidents: list[ID] | None = None
    incident_rows: list[Incident] = []
    spawn_timer: Moment | None = None
    city_serial: Amount | None = None
    research: list[Research] = []
    # Dalsze badania z drzewka. Bot z góry zbiera na nie towary.
    research_later: list[Research] = []
    wonders: list[Wonder] = []
    # Numer gracza jest potrzebny tylko do wpłaty w cud. Nie trafia do bazy ani dziennika.
    player: Amount | None = Field(None, exclude=True, repr=False)
    squad_values: dict[ID, Amount] | None = None
    squad_slots: dict[ID, dict[str, Amount]] = {}
    squad_types: dict[ID, dict[str, ID]] = {}
    squad_marks: list[ID] = []
    dto_counts: dict[ID, Amount] = {}
    deadlines: list[Moment] = []
    stale: list[str] = []
    offers: list[Offer] = []

    @model_validator(mode="after")
    def references(self) -> Self:
        by_id = {b.uid: b for b in self.buildings}
        if len(by_id) != len(self.buildings) or len({o.request_id for o in self.offers}) != len(
            self.offers
        ):
            raise Issue("powtórzony identyfikator")
        if self.assignments is not None and (
            self.workers is None
            or not self.assignments.keys() <= by_id.keys()
            or self.total_workers
            != self.workers
            + self.incident_workers
            + self.wonder_workers
            + self.away_workers
            + sum(self.assignments.values())
        ):
            raise Issue("niespójne przydziały pracowników")
        for p in self.production or []:
            if p.uid not in by_id:
                raise Issue("brak budynku wskazanego w produkcji")
        for o in self.offers:
            if o.uid is not None and o.uid not in by_id:
                raise Issue("nieznany budynek")
            if not set(o.batch) <= by_id.keys() or len(set(o.batch)) != len(o.batch):
                raise Issue("błędna grupa budynków")
            if o.operation == "upgrade" and (
                by_id[o.uid].level is None or o.level <= by_id[o.uid].level
            ):
                raise Issue("nieprawidłowy docelowy poziom budynku")
        return self


class Receipt(Model):
    request_id: ID
    operation: Action
    outcome: Literal["confirmed", "rejected", "unknown", "expired", "already_used"]
    gained: Goods | None = None
    end: Moment | None = None
    battle: Literal["won", "lost", "draw"] | None = None
    losses: Amount | None = None

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.outcome in ("expired", "already_used") and self.operation != "bonus":
            raise Issue("wynik nie pasuje do rodzaju operacji")
        if self.outcome == "confirmed":
            if (
                self.operation
                in (
                    "collect",
                    "collect_sale",
                    "collect_units",
                    "collect_wonder",
                    "reward",
                    "collect_task",
                    "collect_incident",
                    "battle",
                    "bonus",
                )
                and self.gained is None
            ):
                raise Issue("brak danych o uzyskanych zasobach")
            if (
                self.operation in ("produce", "upgrade", "build", "train", "research")
                and self.end is None
            ):
                raise Issue("brak terminu zakończenia")
            if self.operation == "battle" and (self.battle is None or self.losses is None):
                raise Issue("brak wyniku bitwy lub liczby strat")
        return self
