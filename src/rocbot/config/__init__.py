"""Konfiguracja nie pozwala podmienić serwera ani włączyć dostawcy testowego."""

import json
import os
import re
from configparser import ConfigParser, Error
from difflib import get_close_matches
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
SWITCHES = {"moduł_" + name.replace(" ", "_"): key for name, key in MODULE_NAMES.items()}
SWITCHES.update(
    {"walki": "CombatManager", "bonusy": "BonusCodeManager", "incydenty": "IncidentManager"}
)
KEYS["zakupy"] = "allow_purchases"
PRIORITIES = {
    "ProductionManager": "production_priority",
    "ConstructionManager": "construction_priority",
    "ResearchManager": "research_priority",
    "ArmyManager": "army_priority",
    "CombatManager": "battle_priority",
}
CITY_NAMES = {label.casefold(): key for key, label in pl.CITIES.items()}


class Issue(ValueError):
    """Wyłącznie stałe opisy błędów, bez treści otrzymanych od użytkownika."""


class OptionIssue(Issue):
    def __init__(self, key, message):
        self.key = key
        super().__init__(message)


class ConfigError(Error):
    """Oczyszczony opis błędu całego pliku."""


def module_list(raw):
    if raw.casefold() in {"all", "wszystkie"}:
        return MODULES
    result = []
    for pos, entry in enumerate(raw.split(",") if raw else (), 1):
        label = " ".join(entry.split())
        name = MODULE_NAMES.get(label.casefold(), label)
        if name not in MODULES:
            suggestion = get_close_matches(label.casefold(), MODULE_NAMES, n=1, cutoff=0.65)
            error = f"nieznany moduł na pozycji {pos}"
            if not label:
                error = f"pusta nazwa modułu na pozycji {pos}"
            elif label.casefold() in {"all", "wszystkie"}:
                error = "wpisz ALL samodzielnie albo podaj listę nazw"
            elif re.fullmatch(r"[a-zA-ZąćęłńóśźżĄĆĘŁŃÓŚŹŻ _-]{1,40}", label):
                error += f" „{label}”"
            if suggestion:
                error += f". Użyj „{suggestion[0]}”"
            raise OptionIssue("modules", error)
        if name in result:
            raise OptionIssue("modules", f"powtórzona pozycja {pos} „{pl.MODULES[name]}”")
        result.append(name)
    return tuple(result)


POINTS = {"badania": "research", "cud świata": "wonder", "cuda świata": "wonder"}


def points_queue(raw):
    """Kolejka celów dla punktów badań. Puste pole oznacza, że bot ich nie wydaje."""
    result = []
    for entry in raw.split(",") if raw.strip() else ():
        label = " ".join(entry.split())
        name = POINTS.get(label.casefold(), label)
        if name not in POINTS.values() and not re.fullmatch(
            r"(Technology|Wonder)_[a-zA-Z0-9_|]{1,100}", name
        ):
            raise OptionIssue(
                "points_to", "wpisz badania, cud świata albo nazwę Technology_… lub Wonder_…"
            )
        result.append(name)
    return tuple(result)


def options(section):
    values = {}
    switches = {}
    for key, value in section.items():
        if key in SWITCHES:
            module = SWITCHES[key]
            if module in switches:
                raise OptionIssue(key, "powtórzony przełącznik modułu")
            if value.casefold() not in {"tak", "nie"}:
                raise OptionIssue(key, "wpisz TAK lub NIE")
            switches[module] = value.casefold() == "tak"
            continue
        original = key
        key = KEYS.get(key, key)
        if key in values:
            raise OptionIssue(original, "powtórzono ustawienie w dwóch językach")
        if key in {
            "debug",
            "enabled",
            "allow_gems",
            "allow_purchases",
            "rewards",
            "empty_farms",
            "empty_barracks",
            "collect_wonders",
            "finish_upgrades",
            "collect_units",
            "collect_sales",
            "collect_daily",
            "collect_tasks",
            "workshops",
            "start_upgrades",
            "do_research",
            "solve_incidents",
        }:
            value = {"tak": True, "nie": False}.get(value.casefold(), value)
        elif key == "modules":
            value = module_list(value)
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
        elif key == "points_to":
            value = points_queue(value)
        values[key] = value
    if switches:
        modules = list(values.get("modules", ()))
        for module, enabled in switches.items():
            if enabled:
                if module not in modules:
                    modules.append(module)
                if module in PRIORITIES:
                    values.setdefault(PRIORITIES[module], "AUTO")
                if module == "RewardManager":
                    values.setdefault("rewards", True)
            elif module in modules:
                modules.remove(module)
        values["modules"] = tuple(modules)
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
    # Losowa przerwa między odczytami, gdy nie ma nic do zrobienia, w sekundach.
    cycle_pause: tuple[Annotated[int, Field(ge=0, le=86400)], ...] = Field(
        (300, 600), min_length=2, max_length=2
    )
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
    # Nieużywane od 0.16.0, ceny podaje katalog. Starsze pliki nadal się wczytują.
    trade_rates: dict[ID, Annotated[float, Field(gt=0, allow_inf_nan=False)]] = {}
    # Liczba transakcji na dobę. AUTO: ograniczają je miejsca handlowe i handlarze.
    trade_limits: dict[Literal["accept", "create"], Amount] | Literal["AUTO"] = {}
    alliance_limits: dict[ID, Amount] = {}
    blocked_tiles: list[tuple[Amount, Amount]] = Field(default_factory=list, max_length=10000)
    city: CityName = "City_Capital"
    modules: tuple[ID, ...] = ("StatisticsManager",)
    production_priority: tuple[ID, ...] = ()
    empty_farms: bool = False
    empty_barracks: bool = False
    collect_wonders: bool = False
    collect_sales: bool = False
    collect_units: bool = False
    collect_daily: bool = False
    collect_tasks: bool = False
    workshops: bool = False
    start_upgrades: bool = False
    do_research: bool = False
    # Kolejność wydawania punktów badań: research, wonder, Technology_… albo Wonder_…
    points_to: tuple[ID, ...] = ("research",)
    solve_incidents: bool = False
    finish_upgrades: bool = False
    production_minutes: tuple[Annotated[int, Field(ge=1, le=525600)], ...] = ()
    # Poziom gospodarstwa wiejskiego -> minuty -> orientacyjny plon z ustawień.
    farm_yields: dict[Annotated[int, Field(gt=0)], dict[Annotated[int, Field(gt=0)], Amount]] = {}
    worker_reserve: int = Field(0, ge=0, le=1000000)
    construction_priority: tuple[ID, ...] = ()
    research_priority: tuple[ID, ...] = ()
    army_priority: tuple[ID, ...] = ()
    battle_priority: tuple[ID, ...] = ()
    rewards: bool = False
    bonus_codes: tuple[ID, ...] = ()
    # AUTO: koszt z katalogu ograniczają tylko saldo i rezerwy_zasobów.
    spending: dict[ID, Amount] | Literal["AUTO"] = {}
    allow_gems: bool = False
    allow_purchases: bool = False
    resume_generation: int = Field(0, ge=0, le=2**63 - 1)

    @property
    def display_name(self) -> str:
        return self.log_alias or self.id

    @field_validator(
        "modules",
        "production_priority",
        "production_minutes",
        "cycle_pause",
        "points_to",
        "construction_priority",
        "research_priority",
        "army_priority",
        "battle_priority",
        "bonus_codes",
        mode="before",
    )
    @classmethod
    def list_value(cls, value, info):
        if (
            info.field_name in PRIORITIES.values()
            and isinstance(value, str)
            and value.casefold() == "auto"
        ):
            return ("AUTO",)
        items = (
            tuple(x.strip() for x in value.split(","))
            if isinstance(value, str) and value
            else tuple(value)
        )
        if info.field_name != "cycle_pause" and len(set(items)) != len(items):
            raise Issue("powtórzona pozycja na liście")
        if (
            info.field_name in PRIORITIES.values()
            and any(str(x).casefold() == "auto" for x in items)
            and items != ("AUTO",)
        ):
            raise Issue("wpisz AUTO samodzielnie albo podaj listę celów")
        return items

    @field_validator(
        "spending",
        "farm_yields",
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
    def budget(cls, value, info):
        if (
            info.field_name in ("spending", "trade_limits")
            and isinstance(value, str)
            and value.strip().casefold() == "auto"
        ):
            return "AUTO"
        return json.loads(value) if isinstance(value, str) else value

    @model_validator(mode="after")
    def safe(self) -> Self:
        if self.mode != "simulate" and (self.allow_gems or self.allow_purchases):
            raise OptionIssue(
                "allow_gems" if self.allow_gems else "allow_purchases",
                "zakupy i wydawanie klejnotów są zabronione poza symulacją",
            )
        if self.cycle_pause[0] > self.cycle_pause[1]:
            raise OptionIssue("cycle_pause", "podaj najpierw krótszą przerwę, np. 300, 600")
        if not sum(self.weights.values()):
            raise OptionIssue("weights", "co najmniej jedna waga musi być dodatnia")
        if self.mode == "execute" and self.provider != "eu_verified":
            raise OptionIssue("provider", "wykonanie wymaga dostawcy eu_potwierdzone")
        if set(self.modules) - set(MODULES):
            raise Issue("nieznany moduł")
        if self.enabled and (
            bool({"CHANGE_ME", "UZUPELNIJ", "UZUPEŁNIJ"}.intersection((self.world, self.username)))
            or not self.username.isprintable()
            or not self.username.strip()
        ):
            raise OptionIssue(
                "world" if self.world in {"CHANGE_ME", "UZUPELNIJ", "UZUPEŁNIJ"} else "username",
                "uzupełnij użytkownika i świat gry",
            )
        return self


def path(name: str, default: str) -> Path:
    return ROOT / os.environ.get(name, default)


class Paths:
    def __init__(self):
        self.log = path("ROC_LOG_DIR", "var/log")
        self.data = path("ROC_DATA_DIR", "var/data")
        self.config = path("ROC_CONFIG", "konta")
        self.secrets = path("ROC_SECRETS", "secrets")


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


def validation_details(exc: Exception, source="ACC.ini") -> str:
    if isinstance(exc, Issue | ConfigError):
        return str(exc)
    if isinstance(exc, Error):
        line = getattr(exc, "lineno", None)
        if not line and getattr(exc, "errors", None):
            line = exc.errors[0][0]
        where = f"{source}:{line}" if line else source
        key = getattr(exc, "option", None)
        name = f" {key}" if key in KEYS or key in SWITCHES else ""
        return f"{where}{name} — {pl.error_name(type(exc).__name__)}"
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


def option_lines(text):
    """Numery fizycznych wierszy INI. Nie zachowuj wartości ani komentarzy."""
    lines = {}
    section = None
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith((";", "#")):
            continue
        if header := ConfigParser.SECTCRE.match(line):
            section = header["header"]
            lines[section] = {None: number}
        elif section and "=" in line:
            key = line.partition("=")[0].strip().lower()
            lines[section][key] = number
            lines[section][KEYS.get(key, key)] = number
    return lines


def config_detail(section, lines, exc, source):
    positions = lines.get(section, {})
    key = getattr(exc, "key", None)
    if isinstance(exc, ValidationError):
        first = exc.errors(include_input=False, include_url=False)[0]
        cause = first.get("ctx", {}).get("error")
        key = first["loc"][0] if first["loc"] else getattr(cause, "key", None)
    label = section if re.fullmatch(r"[\w.:-]{1,140}", section) else "sekcja konta"
    line = positions.get(key, positions.get(None, "?"))
    name = pl.OPTIONS.get(key, key if key in SWITCHES or key in KEYS else None)
    detail = validation_details(exc)
    if name and not detail.startswith(name):
        detail = f"{name} — {detail}"
    if isinstance(key, str) and key.startswith("moduł_") and key not in SWITCHES:
        hint = get_close_matches(key, SWITCHES, n=1, cutoff=0.75)
        if hint:
            detail += f". Sprawdź „{hint[0]}”"
    return f"{source}:{line} [{label}] {detail}"


# Wzór leży obok kont i nie jest kontem.
EXAMPLE = ".example.ini"


def read_config(source: Path):
    """Konta z katalogu (jeden plik na konto) albo ze starszego, wspólnego pliku ACC.ini."""
    users, displays = set(), set()
    if not source.is_dir():
        return read_file(source, "ACC.ini", users, displays)
    accounts = []
    errors = {}
    files = (p for p in source.iterdir() if p.suffix.casefold() == ".ini")
    for file in sorted(p for p in files if not p.name.casefold().endswith(EXAMPLE)):
        label = f"konta/{file.name}"
        try:
            _, found, wrong = read_file(file, label, users, displays, file.stem)
        except (Error, ValueError, OSError) as exc:
            # Błąd w pliku jednego konta nie zatrzymuje pozostałych.
            detail = validation_details(exc, label)
            errors[label] = detail if label in detail else f"{label} — {detail}"
            continue
        accounts += found
        if wrong:
            errors[label] = ", ".join(wrong.values())
    return Settings(debug=any(a.debug for a in accounts)), accounts, errors


def read_file(file, source, users, displays, name=None):
    """name to nazwa konta z nazwy pliku. Bez niej nazwy podają nagłówki sekcji."""
    ini = ConfigParser(interpolation=None, delimiters=("=",))
    text = file.read_text(encoding="utf-8-sig")
    ini.read_string(text, source=source)
    lines = option_lines(text)
    global_sections = [s for s in ini.sections() if s in ("ogólne", "global")]
    sections = [s for s in ini.sections() if s not in global_sections]
    if name is None:
        known = all(s.startswith(("account:", "konto:")) for s in sections)
        hint = "Użyj [ogólne] i [konto:nazwa]"
    else:
        known = len(sections) == 1 and sections[0] in ("konto", f"konto:{name}", f"account:{name}")
        hint = "W pliku konta zostaw jedną sekcję [konto]. Nazwą konta jest nazwa pliku"
    if ini.defaults() or len(global_sections) > 1 or not known:
        raise ConfigError(f"{source} — nieznana, brakująca lub powtórzona sekcja. {hint}.")
    try:
        base = Settings.model_validate(options(ini[global_sections[0]]) if global_sections else {})
    except ValueError as exc:
        raise ConfigError(config_detail(global_sections[0], lines, exc, source)) from None
    accounts = []
    errors = {}
    aliases = set()
    for index, section in enumerate(ini.sections(), 1):
        if section in global_sections:
            continue
        label = name or section.split(":", 1)[1]
        if label in aliases:
            raise Error("Powtórzony identyfikator konta")
        aliases.add(label)
        try:
            values = options(ini[section])
            if "id" in values:
                raise Issue("nazwę konta podaje nazwa pliku lub nagłówek sekcji")
            # Nazwa konta jest też nazwą hasła i etykietą w logach. Starsze pliki mogą
            # nadal podawać osobny klucz_hasła lub alias_logów.
            values.setdefault("password_secret", label)
            account = Account.model_validate({**base.model_dump(), **values, "id": label})
            if account.enabled:
                key = account.username.casefold()
                if key in users:
                    raise OptionIssue("username", "ten użytkownik ma już włączone konto")
                if account.display_name.casefold() in displays:
                    raise OptionIssue("log_alias", "powtórzony alias logów")
                displays.add(account.display_name.casefold())
                users.add(key)
                accounts.append(account)
        except ValueError as exc:
            errors[index] = config_detail(section, lines, exc, source)
    return base, accounts, errors


def password(source: Path, account: Account) -> SecretStr:
    """Hasło z secrets/<konto>.json albo ze starszego, wspólnego passwords.json."""
    file = source / f"{account.password_secret}.json" if source.is_dir() else source
    try:
        values = json.loads(file.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise Issue("brak pliku z hasłem") from None
    except PermissionError:
        raise Issue("brak uprawnień do odczytu pliku z hasłem") from None
    value = None
    if isinstance(values, dict):
        value = values.get(account.password_secret)
        if value is None and source.is_dir():
            value = values.get("hasło")
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        raise Issue("brak hasła lub niedozwolony format hasła")
    return SecretStr(value)
