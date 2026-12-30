"""Konfiguracja nie pozwala podmienić serwera ani włączyć dostawcy testowego."""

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

from rocbot import pl

ROOT = Path(__file__).resolve().parents[3]
ID = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.:|-]{0,127}$")]
Amount = Annotated[int, Field(strict=True, ge=0, le=2**63 - 1)]
MODULES = tuple(pl.MODULES)
ALIAS = Annotated[
    str, Field(pattern=r"^[a-zA-Z0-9_ąćęłńóśźżĄĆĘŁŃÓŚŹŻ][a-zA-Z0-9_.:ąćęłńóśźżĄĆĘŁŃÓŚŹŻ-]{0,127}$")
]
KEYS = {label: key for key, label in pl.OPTIONS.items()}
MODULE_NAMES = {label: key for key, label in pl.MODULES.items()}
CITY_NAMES = {label.casefold(): key for key, label in pl.CITIES.items()}


class Issue(ValueError):
    """Wyłącznie stałe opisy błędów, bez treści otrzymanych od użytkownika."""


def options(section):
    values = {}
    for key, value in section.items():
        key = KEYS.get(key, key)
        if key in values:
            raise Issue("powtórzono ustawienie w dwóch językach")
        if key in {"debug", "enabled", "allow_gems", "allow_purchases", "rewards"}:
            value = {"tak": True, "nie": False}.get(value.casefold(), value)
        elif key == "modules" and value:
            value = tuple(
                MODULE_NAMES.get(v.strip().casefold(), v.strip()) for v in value.split(",")
            )
        elif key == "city":
            value = CITY_NAMES.get(value.casefold(), value)
        elif key == "provider" and value.casefold() == "eu_tylko_odczyt":
            value = "eu_readonly"
        elif key == "provider" and value.casefold() == "eu_potwierdzone":
            value = "eu_verified"
        elif key == "mode":
            value = {"obserwacja": "observe", "symulacja": "simulate", "wykonanie": "execute"}.get(
                value.casefold(), value
            )
        values[key] = value
    return values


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
            raise Issue(
                "minimalny odstęp przekracza odstęp synchronizacji lub maksymalne opóźnienie"
            )
        return self


class Account(Settings):
    id: ALIAS
    log_alias: ALIAS | None = None

    enabled: bool = False
    world: ALIAS
    username: str = Field(min_length=1, max_length=256, repr=False)
    password_secret: ALIAS
    provider: Literal["eu_readonly", "eu_verified"] = "eu_readonly"
    mode: Literal["observe", "simulate", "execute"] = "observe"
    login_limit: int = Field(3, ge=1, le=10)
    renewal_delay: int = Field(1800, ge=0, le=86400)
    coin_interval: int = Field(7200, ge=600, le=86400)
    weights: dict[Literal["food", "coins", "goods"], Amount] = {
        "food": 50,
        "coins": 40,
        "goods": 10,
    }
    reserves: dict[ID, Amount] = {}
    goals: dict[ID, Amount] = {}
    building_workers: int = Field(0, ge=0)
    army_workers: int = Field(0, ge=0)
    battle_limits: dict[Literal["pve", "encounters", "treasure", "event"], Amount] = {}
    trade_rates: dict[ID, Annotated[float, Field(gt=0, allow_inf_nan=False)]] = {}
    trade_limits: dict[Literal["accept", "create"], Amount] = {}
    alliance_limits: dict[ID, Amount] = {}
    blocked_tiles: list[tuple[Amount, Amount]] = Field(default_factory=list, max_length=10000)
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

    @property
    def display_name(self) -> str:
        return self.log_alias or self.id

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
            raise Issue("powtórzona pozycja na liście")
        return items

    @field_validator(
        "spending",
        "weights",
        "reserves",
        "goals",
        "battle_limits",
        "trade_rates",
        "trade_limits",
        "alliance_limits",
        "blocked_tiles",
        mode="before",
    )
    @classmethod
    def budget(cls, value):
        return json.loads(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def safe(self) -> Self:
        if self.mode != "simulate" and (self.allow_gems or self.allow_purchases):
            raise Issue("zakupy i wydawanie klejnotów są zabronione")
        if not sum(self.weights.values()):
            raise Issue("co najmniej jedna waga musi być dodatnia")
        if self.mode == "execute" and self.provider != "eu_verified":
            raise Issue("wykonanie wymaga dostawcy eu_potwierdzone")
        if set(self.modules) - set(MODULES):
            raise Issue("nieznany moduł")
        if self.enabled and (
            bool({"CHANGE_ME", "UZUPELNIJ", "UZUPEŁNIJ"}.intersection((self.world, self.username)))
            or not self.username.isprintable()
            or not self.username.strip()
        ):
            raise Issue("uzupełnij użytkownika i świat gry")
        return self


def path(name: str, default: str) -> Path:
    return ROOT / os.environ.get(name, default)


class Paths:
    def __init__(self):
        self.log = path("ROC_LOG_DIR", "var/log")
        self.data = path("ROC_DATA_DIR", "var/data")
        self.config = path("ROC_CONFIG", "ACC.ini")
        self.secrets = path("ROC_SECRETS", "secrets/passwords.json")


VALIDATION = {
    "missing": "brak wymaganej wartości",
    "extra_forbidden": "nieznane ustawienie lub pole",
    "greater_than": "wartość musi przekraczać dolną granicę",
    "greater_than_equal": "wartość poniżej minimum",
    "less_than": "przekroczono dopuszczalny zakres",
    "less_than_equal": "wartość powyżej maksimum",
    "string_pattern_mismatch": "nieprawidłowy format identyfikatora",
    "string_type": "oczekiwano tekstu",
    "string_too_short": "tekst jest za krótki",
    "string_too_long": "tekst jest za długi",
    "too_short": "za mało elementów",
    "too_long": "za dużo elementów",
    "bool_parsing": "wpisz tak lub nie",
    "bool_type": "oczekiwano wartości logicznej",
    "int_parsing": "wpisz liczbę całkowitą",
    "int_type": "oczekiwano liczby całkowitej",
    "literal_error": "niedozwolona wartość",
    "dict_type": "oczekiwano obiektu",
    "list_type": "oczekiwano listy",
    "model_type": "nieprawidłowa struktura danych",
}


def validation_details(exc: Exception) -> str:
    if isinstance(exc, Issue):
        return str(exc)
    if not isinstance(exc, ValidationError):
        return pl.error_name(type(exc).__name__)
    details = []
    # Nie wypisujemy surowych wartości, kluczy użytkownika ani opisów z bibliotek.
    for err in exc.errors(include_input=False, include_url=False)[:6]:
        path = ".".join(
            str(p) if isinstance(p, int) else pl.OPTIONS.get(p, pl.FIELDS.get(p, "?"))
            for p in err["loc"]
        )
        cause = err.get("ctx", {}).get("error")
        explanation = (
            str(cause)
            if isinstance(cause, Issue)
            else VALIDATION.get(err["type"], "nieprawidłowa wartość")
        )
        details.append(f"{path} ({explanation})" if path else explanation)
    return ", ".join(details)


def read_config(file: Path):
    ini = ConfigParser(interpolation=None, delimiters=("=",))
    with file.open(encoding="utf-8-sig") as src:
        ini.read_file(src)
    global_sections = [s for s in ini.sections() if s in ("ogólne", "global")]
    if (
        ini.defaults()
        or len(global_sections) > 1
        or any(
            not s.startswith(("account:", "konto:")) and s not in global_sections
            for s in ini.sections()
        )
    ):
        raise Error("Nieznana lub powtórzona sekcja")
    base = Settings.model_validate(options(ini[global_sections[0]]) if global_sections else {})
    accounts = []
    errors = {}
    seen = set()
    aliases = set()
    displays = set()
    for index, section in enumerate(ini.sections(), 1):
        if section in global_sections:
            continue
        label = section.split(":", 1)[1]
        if label in aliases:
            raise Error("Powtórzony identyfikator konta")
        aliases.add(label)
        try:
            values = options(ini[section])
            if "id" in values:
                raise Issue("identyfikator konta podaj w nagłówku sekcji")
            account = Account.model_validate({**base.model_dump(), **values, "id": label})
            if account.enabled:
                key = account.username.casefold()
                if key in seen:
                    raise Issue("ten użytkownik ma już włączone konto")
                if account.display_name.casefold() in displays:
                    raise Issue("powtórzony alias logów")
                displays.add(account.display_name.casefold())
                seen.add(key)
                accounts.append(account)
        except ValueError as exc:
            errors[index] = validation_details(exc)
    return base, accounts, errors


def password(file: Path, account: Account) -> SecretStr:
    values = json.loads(file.read_text(encoding="utf-8"))
    value = values.get(account.password_secret) if isinstance(values, dict) else None
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        raise Issue("brak hasła lub niedozwolony format hasła")
    return SecretStr(value)
