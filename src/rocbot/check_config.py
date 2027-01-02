"""Weryfikacja plików kont i powiązań z sekretami, bez dostępu do gry i SQLite."""

import sys
from configparser import Error

from rocbot import pl
from rocbot.config import PRIORITIES, Paths, password, read_config, validation_details


def check(paths, *, allow_partial=False):
    try:
        _, accounts, errors = read_config(paths.config)
    except (Error, ValueError, OSError) as exc:
        print(validation_details(exc), file=sys.stderr)
        return 6
    for message in errors.values():
        print(message, file=sys.stderr)
    valid = 0
    for a in accounts:
        label = pl.account_label(a.display_name, a.world)
        try:
            password(paths.secrets, a)
        except (OSError, ValueError) as exc:
            hint = (
                f'Sprawdź plik secrets/{a.id}.json z wpisem {{"hasło": "..."}}'
                if paths.secrets.is_dir()
                else "Wpis w pliku z hasłami musi mieć nazwę konta"
            )
            print(f"[{label}] hasło — {validation_details(exc)}. {hint}", file=sys.stderr)
            continue
        valid += 1
        modules = ", ".join(pl.MODULES[m] for m in a.modules) or "tylko synchronizacja"
        mode = {"execute": "wykonanie", "observe": "obserwacja", "simulate": "symulacja"}[a.mode]
        print(f"[{label}] Tryb {mode}. Włączone moduły ({len(a.modules)}) — {modules}")
        for module, key in PRIORITIES.items():
            if module in a.modules and not getattr(a, key):
                print(
                    f"[{label}] {pl.MODULES[module]} — pomijam wybór nowych zleceń, puste {pl.OPTIONS[key]}"
                )
    if not accounts and not errors:
        print("Brak aktywnych kont")
    invalid = bool(errors or valid < len(accounts))
    return 6 if invalid and not (allow_partial and valid) else 0


if __name__ == "__main__":
    raise SystemExit(check(Paths(), allow_partial="--allow-partial" in sys.argv[1:]))
