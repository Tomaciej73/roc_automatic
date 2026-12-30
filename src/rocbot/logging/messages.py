"""Krótkie komunikaty do konsoli i pola message w JSONL."""

from datetime import datetime

from rocbot import pl


def value(name, value, zone):
    if value is None:
        return "brak danych"
    if name == "mode":
        return {"observe": "obserwacja", "simulate": "symulacja", "execute": "wykonanie"}.get(
            value, value
        )
    if isinstance(value, bool):
        return "tak" if value else "nie"
    if name == "provider":
        return {"eu_readonly": "eu_tylko_odczyt", "eu_verified": "eu_potwierdzone"}.get(
            value, value
        )
    if name == "reason":
        return pl.reason(value)
    if name == "city":
        return pl.CITIES.get(value, value)
    if name == "battle":
        return {"won": "zwycięstwo", "lost": "porażka", "draw": "remis"}.get(
            value, "nierozstrzygnięta"
        )
    if name == "selection":
        return pl.OPTIONS.get(value, "spełniono wymagania").replace("_", " ")
    if name in ("end", "next_sync", "next_free") and isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, zone).isoformat(timespec="seconds")
    if isinstance(value, dict):
        return ", ".join(f"{k}={v}" for k, v in value.items()) or "brak"
    if isinstance(value, (tuple, list)):
        return ", ".join(map(str, value)) or "brak"
    if isinstance(value, float):
        return f"{value:.2f}".replace(".", ",")
    return value


def short_time(timestamp, zone):
    return datetime.fromtimestamp(timestamp, zone).strftime("%H:%M:%S") if timestamp else "–"


def duration(ms):
    return f"{ms / 1000:.1f} s".replace(".", ",") if ms >= 1000 else f"{ms:g} ms".replace(".", ",")


def people(free, busy):
    available = "1 wolny" if free == 1 else f"{free} wolnych"
    if busy is None:
        return f"Pracownicy: {available} - brak danych o zajętych"
    assigned = "1 zajęty" if busy == 1 else f"{busy} zajętych"
    return f"Pracownicy: {available} - {assigned}"


def queue(d, zone):
    farm = f"Gospodarstwo {d['kind']} {d['farm']} (poz. {d['level_now'] or '?'})"
    jobs = f"kolejka {d['jobs']}/{d['slots'] or '?'}"
    if not d["jobs"]:
        return f"{farm}: {jobs}, brak zleceń"
    parts = [jobs, f"gotowe {d['ready_count']}", f"w toku {d['running']}", f"czeka {d['waiting']}"]
    if d["end"]:
        parts.append(f"koniec o {short_time(d['end'], zone)}")
    return f"{farm}: " + ", ".join(parts)


def describe(payload, zone):
    module, op, result = payload["module"], payload["operation"], payload["result"]
    d = payload["details"]
    action = pl.OPERATIONS.get(op, op)
    outcome = pl.RESULTS.get(result, result)
    reason = pl.reason(d["reason"]) if "reason" in d else ""
    elapsed = f" ({duration(d['ms'])})" if "ms" in d else ""
    if module == "http":
        if result == "response":
            method = d.get("method", "")
            return f"{method} {op} → {d['status']}{elapsed}".strip()
        if result == "rate_limit":
            return f"{op}: następne żądanie za {d['wait_s']:g} s".replace(".", ",")
    if op == "credentials_or_provider":
        if d.get("reason") == "missing_password":
            return f"Problem z logowaniem: {reason}"
        return f"Problem z konfiguracją konta: {outcome}"
    if module == "storage" and result in {"found", "created"}:
        return outcome.capitalize()
    if op == "roster":
        if result == "decoded":
            return people(d["free"], d["assigned_count"])
        return f"Pracownicy: brak danych ({reason})"
    if op == "queue" and result == "decoded":
        return queue(d, zone)
    if op == "inventory" and result in {"decoded", "unavailable"}:
        if result == "unavailable":
            return "Magazyn: brak danych"
        balances = "kompletne" if d["required_balances"] else "niepełne"
        return f"Magazyn: salda {d['inventory_count']}, dane o żywności, monetach i klejnotach {balances}"
    if op == "snapshot" and result == "validated":
        jobs = value("production", d["production"], zone)
        return f"Miasto: budynki {d['buildings']}, zlecenia {jobs}, możliwe działania {d['offers']}"
    if op == "account" and result == "validated":
        return f"Wersja gry {d['client_version']}, serwer {d['server']}"
    if op == "startup" and result == "Any":
        return f"Komunikaty: {d['messages']}, typy {d['types']}, rozmiar {d['response_bytes']} B"
    if op == "gamedesign" and result == "BuildingDefinitionDTO":
        return f"Definicje budynków: {d['count']} ({d['response_bytes']} B)"
    if op == "profile" and result == "loaded":
        return (
            f"Diagnostyka włączona, moduły {len(d['enabled_modules'])}, "
            f"synchronizacja co {d['sync_interval']} s, odstęp żądań {d['min_interval']} s"
        )
    if op == "validate" and result == "loaded":
        return f"Włączone konta: {d['enabled']}"
    if op == "restore" and result == "ready":
        if "delay_s" in d:
            return f"Start za {d['delay_s']} s" if d["delay_s"] else "Start od razu"
        mode = value("mode", d["mode"], zone)
        provider = "tylko odczyt" if d["provider"] == "eu_readonly" else "zweryfikowane operacje"
        return f"Tryb: {mode}, dostawca EU ({provider})"
    if op == "login" and result == "authenticated":
        return f"Zalogowano{elapsed}"
    if op == "sync" and result == "validated":
        city = value("city", d["city"], zone)
        jobs = value("production", d["production"], zone)
        free = value("workers", d["workers"], zone)
        return f"{city}: budynki {d['count']}, zlecenia {jobs}, wolni pracownicy {free}{elapsed}"
    if op == "plan" and result == "queued":
        return f"Zaplanowano synchronizację na {short_time(d['next_sync'], zone)}"
    if op == "cycle" and result == "scheduled":
        return f"Cykl zakończony{elapsed}, następna synchronizacja o {short_time(d['next_sync'], zone)}"
    if op == "plan_actions" and result == "analyzed":
        return f"Działania do sprawdzenia: {d['candidates']} z {d['offers']}"
    if module == "StatisticsManager" and result == "analyzed":
        return f"Budynki: {d['buildings']}, kultura {d['culture']}, zbiory z ostatniej godziny: {value('hour', d['hour'], zone)}"
    if module == "WorkerManager" and result == "analyzed":
        text = f"Wolni: {d['available']}, rezerwa {d['reserve']}, do pracy {d['usable']}"
        if d["next_free"]:
            text += f", najbliższe zwolnienie o {short_time(d['next_free'], zone)}"
        return text
    if module == "CityOptimizer" and result == "estimate":
        text = f"Pełna premia: {d['full']}/{d['eligible']} budynków"
        return text + (f". {d['recommendation']}" if d.get("recommendation") else "")
    if result in {"paused", "NOT_SUPPORTED", "skipped"} and reason:
        label = "Wstrzymano konto" if result == "paused" else "Pominięto"
        if op not in {"task", "restore", "cycle", "pause"}:
            label += f" ({action})"
        if d.get("target"):
            label += f" {d['target']}"
        return f"{label}: {reason}"
    if result == "started":
        if op == "task":
            return "Rozpoczęto analizę"
        if op in {"login", "cycle"}:
            return "Rozpoczęto logowanie" if op == "login" else "Rozpoczęto cykl"
    if op == "startup" and module == "service":
        if result == "starting":
            return f"Uruchamianie RoCBot {d['version']}"
        if result == "ready":
            return f"Usługa gotowa, zaplanowane zadania: {d['pending']}"
        return outcome.capitalize()

    body = outcome if op == "task" else f"{action}: {outcome}"
    parts = []
    for key, val in d.items():
        if val is None or val == {} or val == [] or key == "ms":
            continue
        if key == "trace":
            parts.append(str(val).split(" > ")[-1])
        elif key == "reason":
            parts.append(reason)
        else:
            label = pl.FIELDS.get(key, key).replace("_", " ")
            item = (
                short_time(val, zone)
                if key in {"next_sync", "next_free", "end"}
                else value(key, val, zone)
            )
            parts.append(f"{label} {item}")
    return body[:1].upper() + body[1:] + (", " + ", ".join(parts) if parts else "") + elapsed
