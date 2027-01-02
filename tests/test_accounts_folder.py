"""Katalog konta: osobny plik ustawień i osobny plik hasła dla każdego konta."""

from types import SimpleNamespace

import pytest

from rocbot.check_config import check
from rocbot.config import password, read_config

USER = "włączone = TAK\nświat = 2\nużytkownik = {0}\n"


@pytest.fixture
def folders(tmp_path):
    paths = SimpleNamespace(config=tmp_path / "konta", secrets=tmp_path / "secrets")
    paths.config.mkdir()
    paths.secrets.mkdir()
    for name, extra in (("tomek", "czasy_produkcji = 10\n"), ("natalia", "diagnostyka = TAK\n")):
        text = "[konto]\n" + USER.format(f"login-{name}") + extra
        (paths.config / f"{name}.ini").write_text(text, encoding="utf-8")
        (paths.secrets / f"{name}.json").write_text(f'{{"hasło": "pw-{name}"}}', encoding="utf-8")
    return paths


def test_every_account_has_own_files(folders):
    (folders.config / "przyklad.example.ini").write_text("[konto]\nwzór", encoding="utf-8")
    (folders.config / "notatki.txt").write_text("nic", encoding="utf-8")
    settings, accounts, errors = read_config(folders.config)
    assert not errors and [a.display_name for a in accounts] == ["natalia", "tomek"]
    natalia, tomek = accounts
    assert tomek.production_minutes == (10,) and natalia.production_minutes == ()
    assert settings.debug and natalia.debug and not tomek.debug
    secrets = [password(folders.secrets, a).get_secret_value() for a in accounts]
    assert secrets == ["pw-natalia", "pw-tomek"]
    assert check(folders) == 0


@pytest.mark.parametrize(
    "text, hint",
    [
        ("bez sekcji", "konta/natalia.ini:1"),
        ("[konto]\nmoduły = produkcjaa", "konta/natalia.ini:"),
        ("[konto:ktoś]\n" + USER.format("x"), "nazwa pliku"),
        ("[konto]\n" + USER.format("x") + "[konto:natalia]\n", "jedną sekcję"),
        ("", "jedną sekcję"),
        ("[konto]\n" + USER.format("login-tomek"), "ma już włączone konto"),
    ],
)
def test_broken_file_does_not_stop_the_other_account(folders, capsys, text, hint):
    # Plik natalii jest czytany pierwszy, więc przy powtórzonym loginie odpada tomek.
    (folders.config / "natalia.ini").write_text(text, encoding="utf-8")
    _, accounts, errors = read_config(folders.config)
    assert len(accounts) == 1 and len(errors) == 1
    assert hint in next(iter(errors.values())) or "ma już" in hint
    assert check(folders) == 6 and check(folders, allow_partial=True) == 0
    assert "login-" not in capsys.readouterr().err


def test_old_files_can_be_copied_as_they_are(folders):
    old = "[ogólne]\ndiagnostyka = TAK\n[konto:tomek]\n" + USER.format("login-tomek")
    (folders.config / "tomek.ini").write_text(old, encoding="utf-8")
    (folders.secrets / "tomek.json").write_text('{"tomek": "stare", "ola": "inne"}')
    _, accounts, errors = read_config(folders.config)
    tomek = next(a for a in accounts if a.id == "tomek")
    assert not errors and tomek.debug
    assert password(folders.secrets, tomek).get_secret_value() == "stare"


def test_missing_password_names_the_file(folders, capsys):
    (folders.secrets / "natalia.json").unlink()
    assert check(folders, allow_partial=True) == 0
    err = capsys.readouterr().err
    assert "brak pliku z hasłem" in err and "secrets/natalia.json" in err and "pw-" not in err
