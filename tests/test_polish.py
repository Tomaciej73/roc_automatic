"""Sprawdzamy polski interfejs oraz zachowanie starszych konfiguracji."""

import logging

import pytest

from rocbot import pl
from rocbot.accounts import Runner
from rocbot.config import ROOT, Account, read_config
from rocbot.logging import LOG, configure, event, failure
from rocbot.tasks import MANAGERS
from rocbot.validation import ProtocolError


def test_all_options_and_modules():
    assert set(Account.model_fields) - {"id"} == pl.OPTIONS.keys()
    assert MANAGERS.keys() == pl.MODULES.keys()


def test_unicode_config(tmp_path):
    file = tmp_path / "ACC.ini"
    text = (ROOT / "ACC.example.ini").read_text()
    text = (
        text.replace("włączone = nie", "włączone = tak", 1)
        .replace("pierwsze", "Łódź")
        .replace("UZUPEŁNIJ", "Świat", 1)
        .replace("UZUPEŁNIJ", "Żaneta", 1)
    )
    text = text.replace("diagnostyka = nie", "diagnostyka = TAK", 1)
    text = "\n".join(line for line in text.splitlines() if not line.startswith("moduł_"))
    text = text.replace("[konto:Łódź]", "[konto:Łódź]\nmoduły = " + ", ".join(pl.MODULES.values()))
    text = text.replace("miasto = Stolica", "miasto = Majowie")
    file.write_text(text, encoding="utf-8-sig")
    settings, accounts, errors = read_config(file)
    assert not errors and len(accounts) == 1
    a = accounts[0]
    assert settings.debug and a.debug and a.modules == tuple(pl.MODULES)
    # Jedna nazwa z nagłówka wystarcza za klucz hasła i nazwę w logach.
    assert "klucz_hasła" not in text and "alias_logów" not in text
    assert a.id == a.password_secret == a.display_name == "Łódź" and a.username == "Żaneta"
    assert a.city == "City_Mayas" and a.worker_reserve == 2


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        ("minimalny_odstęp = 0", "wartość poniżej minimum"),
        ("diagnostyka = chyba", "wpisz tak lub nie"),
        ("zezwól_na_klejnoty = tak", "wydawanie klejnotów są zabronione"),
        ("zezwól_na_zakupy = TAK", "zakupy"),
        ("moduły = produkcja, ProductionManager", "powtórzona pozycja"),
        ("moduły = testowy", "nieznany moduł"),
        ("enabled = yes", "powtórzono ustawienie"),
        ("klucz_prywatny = niewidoczny", "nieznane ustawienie"),
    ],
)
def test_invalid_pl_section(tmp_path, setting, message):
    file = tmp_path / "ACC.ini"
    file.write_text(f"""[konto:źle]
włączone = tak
użytkownik = żółw
klucz_hasła = klucz
świat = W
{setting}

[account:legacy]
enabled = true
username = other
world = W
password_secret = b
modules = StatisticsManager
""")
    _, accounts, errors = read_config(file)
    assert len(accounts) == 1 and accounts[0].id == "legacy"
    assert message in errors[1]
    assert "niewidoczny" not in errors[1] and "klucz_prywatny" not in errors[1]


@pytest.fixture
def journal(tmp_path):
    root = logging.getLogger()
    original = root.handlers.copy()
    handler = configure(tmp_path)
    try:
        yield tmp_path / "roc.log"
    finally:
        LOG.removeHandler(handler)
        handler.close()
        root.handlers = original


def test_technical_log(journal, account):
    a = account.model_copy(update={"debug": True, "id": "Łódź"})
    event(a, "http", "city", "response", level="DEBUG", status=200, elapsed=0.012)
    event(a, "tasks", "battle", "confirmed", battle="won", losses=2)
    failure(a, "accounts", "pause", ProtocolError("dane prywatne"), reason="wire_field_3")
    event(a, "scheduler", "cycle", "paused", reason="login_http_401")
    event(None, "process", "stderr", "captured", text="hasło=niejawne")
    logging.getLogger("apscheduler.scheduler").warning("prywatny komunikat źródłowy")
    log = journal.read_text()
    assert "[DIAGNOSTYKA] [Łódź] [HTTP] świat=W operacja=odczyt miasta" in log
    assert "kod_HTTP=200 czas_ms=12,00" in log
    assert "wynik_bitwy=zwycięstwo straty=2" in log
    assert "błąd protokołu" in log and "kodowanie pola 3" in log
    assert "powód=logowanie (HTTP 401)" in log
    assert "[OSTRZEŻENIE] [-] [harmonogram APScheduler]" in log
    assert "[UKRYTO]" in log and not any(
        s in log for s in ("niejawne", "prywatn", "reason=", "result=")
    )


async def test_unsupported_explained(journal, account, provider, store):
    provider.capabilities = frozenset()
    provider.data.update(workers=None, production=None, offers=[])
    await Runner(account, provider, store).cycle()
    log = journal.read_text()
    assert "funkcja nieobsługiwana" in log
    assert "brak danych o dostępnych pracownikach" in log
    assert "brak progów premii kulturowej" in log
    assert "dostawca nie obsługuje tej operacji w grze" in log
    assert "NOT_SUPPORTED" not in log and "None" not in log and "ProductionManager" not in log
    assert not provider.executed
