"""Configuration has no way to select the test provider or set an arbitrary URL."""

import json
import os
from configparser import ConfigParser, Error
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)

ROOT = Path(__file__).resolve().parents[3]
ID = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.:-]{0,127}$")]
Amount = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
MODULES = (
    "StatisticsManager",
    "CityOptimizer",
    "ResourceCollector",
    "WorkerManager",
    "ProductionManager",
    "ConstructionManager",
    "ResearchManager",
    "ArmyManager",
    "CombatManager",
    "RewardManager",
    "BonusCodeManager",
)
type CityName = Literal["City_Capital", "City_Egypt", "City_Arabia", "City_Mayas"]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    debug: bool = False
    min_interval: int = Field(10, ge=1, le=3600)
    sync_interval: int = Field(1800, ge=60, le=86400)
    timeout: int = Field(30, ge=1, le=120)
    max_backoff: int = Field(21600, ge=60, le=604800)

    @model_validator(mode="after")
    def limits(self) -> Self:
        if self.min_interval > min(self.sync_interval, self.max_backoff):
            raise ValueError("interval")
        return self


class Account(Settings):
    id: ID
    enabled: bool = False
    world: ID
    username: str = Field(min_length=1, max_length=256, repr=False)
    password_secret: ID
    provider: Literal["eu_readonly"] = "eu_readonly"
    city: CityName = "City_Capital"
    modules: tuple[ID, ...] = ("StatisticsManager",)
    production_priority: tuple[ID, ...] = ()
    worker_reserve: int = Field(0, ge=0, le=1000000)
    construction_priority: tuple[ID, ...] = ()
    research_priority: tuple[ID, ...] = ()
    army_priority: tuple[ID, ...] = ()
    battle_priority: tuple[ID, ...] = ()
    rewards: bool = False
    bonus_codes: tuple[ID, ...] = ()
    spending: dict[ID, Amount] = {}
    allow_gems: bool = False
    allow_purchases: bool = False
    resume_generation: int = Field(0, ge=0, le=2**63 - 1)

    @field_validator(
        "modules",
        "production_priority",
        "construction_priority",
        "research_priority",
        "army_priority",
        "battle_priority",
        "bonus_codes",
        mode="before",
    )
    @classmethod
    def list_value(cls, value):
        items = (
            tuple(x.strip() for x in value.split(","))
            if isinstance(value, str) and value
            else tuple(value)
        )
        if len(set(items)) != len(items):
            raise ValueError("duplicates")
        return items

    @field_validator("spending", mode="before")
    @classmethod
    def budget(cls, value):
        return json.loads(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def safe(self) -> Self:
        if self.allow_gems or self.allow_purchases or set(self.modules) - set(MODULES):
            raise ValueError("unsafe or unknown option")
        if self.enabled and (
            "CHANGE_ME" in (self.world, self.username)
            or not self.username.isprintable()
            or not self.username.strip()
        ):
            raise ValueError("account incomplete")
        return self


def path(name: str, default: str) -> Path:
    return ROOT / os.environ.get(name, default)


class Paths:
    def __init__(self):
        self.log = path("ROC_LOG_DIR", "var/log")
        self.data = path("ROC_DATA_DIR", "var/data")
        self.config = path("ROC_CONFIG", "ACC.ini")
        self.secrets = path("ROC_SECRETS", "secrets/passwords.json")


def validation_details(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        # Never include input, ctx, URLs, unknown dictionary keys or exception text.
        known = set(Account.model_fields) | {
            "buildings",
            "resources",
            "workers",
            "offers",
            "production",
            "uid",
            "cost",
            "end",
            "operation",
            "quantity",
            "result",
            "target",
            "level",
            "culture",
            "duration",
            "name",
            "code",
            "available",
            "request_id",
            "outcome",
        }
        return ",".join(
            ".".join(str(p) if isinstance(p, int) or p in known else "?" for p in err["loc"])
            + "/"
            + err["type"]
            for err in exc.errors(include_input=False, include_context=False)[:6]
        )
    return type(exc).__name__


def read_config(file: Path):
    ini = ConfigParser(interpolation=None, delimiters=("=",))
    with file.open(encoding="utf-8") as src:
        ini.read_file(src)
    if ini.defaults() or any(
        not s.startswith("account:") and s != "global" for s in ini.sections()
    ):
        raise Error("unknown section")
    base = Settings.model_validate(dict(ini["global"]) if "global" in ini else {})
    accounts = []
    errors = {}
    seen = set()
    for index, section in enumerate(ini.sections()):
        if section == "global":
            continue
        label = section.removeprefix("account:")
        try:
            values = dict(ini[section])
            if "id" in values:
                raise ValueError("reserved")
            account = Account.model_validate({**base.model_dump(), **values, "id": label})
            if account.enabled:
                key = account.username.casefold()
                if key in seen:
                    raise ValueError("duplicate login")
                seen.add(key)
                accounts.append(account)
        except (ValidationError, ValueError) as exc:
            errors[f"section_{index}"] = validation_details(exc)
    return base, accounts, errors


def password(file: Path, account: Account) -> SecretStr:
    values = json.loads(file.read_text(encoding="utf-8"))
    value = values.get(account.password_secret) if isinstance(values, dict) else None
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        raise ValueError("missing secret")
    return SecretStr(value)
