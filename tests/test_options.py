from types import SimpleNamespace

import pytest

from rocbot import pl
from rocbot.check_config import check
from rocbot.config import MODULES, read_config
from rocbot.models import Snapshot
from rocbot.tasks import ProductionManager

BASE = """[ogólne]
diagnostyka = TAK
[konto:test]
włączone = TAK
świat = 2
użytkownik = private@example.org
klucz_hasła = private_key
"""


def load(tmp_path, text):
    path = tmp_path / "ACC.ini"
    path.write_text(BASE + text, encoding="utf-8-sig")
    _, accounts, errors = read_config(path)
    assert not errors
    return accounts[0]


@pytest.mark.parametrize("names", ["ALL", "all", "Wszystkie", ", ".join(pl.MODULES.values())])
def test_all(names, tmp_path):
    a = load(tmp_path, "moduły = " + names)
    assert a.modules == MODULES
    assert a.production_priority == () and not a.allow_gems and not a.allow_purchases


def test_switches(tmp_path, data):
    a = load(tmp_path, "moduł_produkcja=TaK\nmoduł_bitwy=nie\nmoduł_nagrody=TAK\nzakupy=NIE")
    assert a.modules == ("ProductionManager", "RewardManager") and a.rewards
    assert a.production_priority == ("AUTO",)
    state = Snapshot.model_validate(data)
    assert ProductionManager().select(a, state) == state.offers
    a = load(tmp_path, "moduł_produkcja=TAK\npriorytety_produkcji=\n")
    assert not ProductionManager().select(a, state)
    a = load(tmp_path, "moduły=ALL\nwalki=nie\nbonusy=nie\nmoduł_produkcja=NIE")
    assert set(a.modules) == set(MODULES) - {
        "CombatManager",
        "BonusCodeManager",
        "ProductionManager",
    }


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("moduły=statystyki, produkcjaa", "produkcja"),
        ("moduły=ALL, produkcja", "samodzielnie"),
        ("moduł_produkcja=czasem", "TAK lub NIE"),
        ("moduł_produkca=TAK", "moduł_produkcja"),
        ("rezerwa_pracowników=-1", "rezerwa_pracowników"),
        ("czasy_produkcji=0", "czasy_produkcji"),
        ("priorytety_produkcji=AUTO,food", "samodzielnie"),
        ("zezwól_na_zakupy=TAK", "symulacją"),
        ("plony_farmy_wiejskiej=blad", "plony_farmy_wiejskiej"),
        ("moduły=statystyki,", "pusta nazwa"),
    ],
)
def test_diagnostic_location(line, expected, tmp_path, capsys):
    path = tmp_path / "ACC.ini"
    path.write_text(BASE + "; przykład\n" + line, encoding="utf-8-sig")
    assert check(SimpleNamespace(config=path, secrets=tmp_path / "secret")) == 6
    msg = capsys.readouterr().err
    assert "ACC.ini:9 [konto:test]" in msg and expected in msg
    assert "private" not in msg


def test_validation_never_echoes_credentials(tmp_path, capsys):
    path = tmp_path / "ACC.ini"
    path.write_text(BASE + "moduły=ALL", encoding="utf-8")
    keys = tmp_path / "secret"
    paths = SimpleNamespace(config=path, secrets=keys)
    keys.write_text("{}")
    assert check(paths) == 6
    assert "private" not in capsys.readouterr().err
    keys.write_text('{"private_key":"private_password"}')
    assert check(paths) == 0
    assert "private" not in capsys.readouterr().out


def test_minutes_and_yields(tmp_path, data, offer):
    a = load(
        tmp_path, 'moduł_produkcja=TAK\nplony_farmy_wiejskiej={"6":{"2":300,"10":1215,"60":4800}}'
    )
    data["buildings"][0].update(name="Building_BronzeAge_Farm_Rural_3", level=6)
    data["offers"] = [dict(offer, request_id=str(t), duration=t * 60) for t in (60, 10, 2)]
    state = Snapshot.model_validate(data)
    manager = ProductionManager()
    # Ręczne plony do porównań w logach nie sterują wyborem w grze.
    assert [o.duration for o in manager.select(a, state)] == [3600, 600, 120]
    for row, quantity in zip(data["offers"], (4800, 1215, 300), strict=True):
        row["output"] = {"food": quantity}
    state = Snapshot.model_validate(data)
    assert [o.duration for o in manager.select(a, state)] == [120, 600, 3600]
    a = load(tmp_path, "moduł_produkcja=TAK\nczasy_produkcji=60,10")
    assert [o.duration for o in manager.select(a, state)] == [3600, 600]
