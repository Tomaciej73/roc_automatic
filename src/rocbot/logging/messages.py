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
    kind = {"wiejskie": "wiejska", "domowe": "domowa"}.get(d["kind"], "inna")
    farm = f"Farma {d['farm']} {kind} p.{d['level_now'] or '?'}"
    jobs = f"kolejka {d['jobs']}/{d['slots'] or '?'}"
    if not d["jobs"]:
        reason = pl.reason(d["reason"]) if d.get("reason") else "brak zleceń"
        if d.get("reason") == "workers":
            reason = f"wolni {d['available']}, potrzeba {d['required']} + rezerwa {d['reserve']}"
        elif d.get("reason") == "farm_duration":
            seconds = d["duration"]
            length = f"{seconds // 60} min" if seconds % 60 == 0 else f"{seconds} s"
            reason = f"{length} poza listą czasy_produkcji"
        return f"{farm}: {jobs}, {reason}"
    parts = [jobs, f"gotowe {d['ready_count']}", f"w toku {d['running']}", f"czeka {d['waiting']}"]
    if d["end"]:
        parts.append(f"koniec o {short_time(d['end'], zone)}")
    times = [f"{n // 60}m" if n and n % 60 == 0 else f"{n}s" if n else "?" for n in d["durations"]]
    estimates = d["yields"]
    suffix = f", ~{sum(estimates)} szt." if estimates and all(estimates) else ""
    durations = f"{len(times)}×{times[0]}" if len(set(times)) == 1 else "/".join(times)
    return f"{farm}: " + ", ".join(parts) + " · " + durations + suffix


def describe(payload, zone):
    module, op, result = payload["module"], payload["operation"], payload["result"]
    d = payload["details"]
    action = pl.OPERATIONS.get(op, op)
    outcome = pl.RESULTS.get(result, result)
    reason = pl.reason(d["reason"]) if "reason" in d else ""
    elapsed = f" ({duration(d['ms'])})" if "ms" in d else ""
    if result == "check_units":
        if op == "restore":
            return (
                "Wznawiam sprawdzanie odbioru wojska z poprzedniej wersji. Bez ponawiania zlecenia."
            )
        counts = value("reply_counts", d["reply_counts"], zone)
        return f"Sprawdzę odbiór wojska przy kolejnym odczycie. Odpowiedź HTTP 200 · {counts}"
    if result in {"check_state", "overspent"}:
        counts = value("reply_counts", d["reply_counts"], zone)
        next_step = "Rozstrzygnie to stan miasta"
        if result == "overspent":
            next_step = f"Różnica {value('missing', d['missing'], zone)}"
        return f"{action.capitalize()}: {outcome}. {next_step} · {counts}"
    if op == "task" and result == "nothing":
        return f"Nic do zrobienia w tej chwili{elapsed}"
    if op == "needs":
        rows = [
            f"{r['item']} {r['missing']} na {r['goal']}"
            + (
                ""
                if r["made"]
                else " (do kupienia na rynku)"
                if r.get("market")
                else " (miasto tego nie produkuje)"
            )
            for r in d["needs"]
        ]
        return "Najbliższe braki: " + ", ".join(rows)
    if result == "region_needed":
        places = ", ".join(d["regions"])
        return (
            f"Badanie {d['target']} opłacone. Żeby je odblokować, zdobądź na mapie region {places}"
        )
    if op == "game_version":
        seen = d["client_version"]
        if result == "version_check":
            return f"Nowa wersja gry {seen}. Sprawdzam zgodność, pobieram około 150 MB"
        if result == "version_compatible":
            return f"Nowa wersja gry {seen}, zgodna. Pracuję dalej"
        if result == "orders_held":
            return f"Wersja gry {seen}: zlecenia wstrzymane, tylko czytam miasto"
        if result == "version_changed":
            rest = d["count"] - len(d["changes"])
            more = f" i {rest} innych" if rest > 0 else ""
            what = f"zmienia format ({'; '.join(d['changes'])}{more})"
        else:
            what = "nie daje się sprawdzić, ponowię za godzinę"
        return f"Nowa wersja gry {seen} {what}. Wstrzymuję zlecenia, miasto czytam dalej"
    if op == "collect_units" and result == "unconfirmed":
        text = "Odbiór wojska niepotwierdzony. Zapisy zablokowane, ponowię tylko odczyt."
        if d.get("expected") is not None:
            text += f" Oczekiwano +{d['expected']}."
        if d.get("before") is not None:
            text += f" Stan {d['before']} → {value('after', d.get('after'), zone)}."
        if d.get("jobs") is not None:
            text += f" Zlecenia w koszarach {d['jobs']}."
        return text
    if (
        result == "backoff"
        and d.get("next_sync")
        and d.get("reason") in {"session_taken", "session_expired", "new_version", "login_window"}
    ):
        return f"{reason.capitalize()}. Kolejne logowanie o {short_time(d['next_sync'], zone)}"
    if op == "validate" and result in {"invalid_account", "invalid"}:
        return d["fields"]
    if op == "farm_plan":
        return f"Farma {d['farm']}: porównanie z ustawieniami, {d['minutes']} min ≈ {d['quantity']} szt. (szacunek)"
    if op == "farm_variants":

        def variant(r):
            seconds = r["duration"]
            period = f"{seconds // 60}m" if seconds % 60 == 0 else f"{seconds}s"
            return f"{period} ≈ {r['quantity']} szt. ({r['workers']} os.)"

        bonus = f"+{d['bonus']}%" if d["bonus"] is not None else "plon bazowy"
        return f"Farma {d['farm']} · {bonus} · " + " / ".join(map(variant, d["variants"]))
    if op == "upgrade_timer":
        workers = value("workers", d["workers"], zone)
        return f"Ulepszenie {d['building']} p.{d['level_now']}, obsada {workers}, koniec {short_time(d['end'], zone)}"
    if op == "trade_summary":
        free = value("trade_free", d["trade_free"], zone)
        accepted = value("trade_accepted", d["trade_accepted"], zone)
        return f"Handel: wolne miejsca {free}/{d['slots']}, sprzedaże do odbioru {accepted}"
    if op == "barracks":
        kind = d["building"].split("_Barracks_")[-1].split("_")[0]
        label = {"Infantry": "piechoty", "Cavalry": "kawalerii", "Ranged": "łuczników"}.get(
            kind, kind
        )
        times = ", ".join(f"{n} s" if n else "?" for n in d["durations"])
        workers = value("workers", d["workers"], zone)
        quantities = d.get("quantities") or []
        details = (
            f" · jednostki {' + '.join(map(str, quantities))}"
            if quantities and all(quantities)
            else ""
        )
        if not quantities and d.get("variants"):
            option = d["variants"][0]
            details = (
                f" · do {option['quantity']} szt., {option['workers']} os., {option['duration']} s"
            )
            if d.get("training_sizes"):
                details += " · brakuje " + " + ".join(map(str, d["training_sizes"]))
            if not option.get("cost"):
                details += " · brak potwierdzonego kosztu"
        return (
            f"Koszary {label} p.{d['level_now'] or '?'}: kolejka {d['jobs']}/{d['slots'] or '?'}, "
            f"gotowe {d['ready_count']}, obsada {workers}"
            + (" · " + times if times else "")
            + details
        )
    if op == "daily":
        index = d["daily_index"] if d["daily_index"] is not None else "?"
        if d.get("daily_next"):
            eta = datetime.fromtimestamp(d["daily_next"], zone).strftime("%d.%m %H:%M:%S")
            status = "do odebrania od" if d["due"] else "następny"
            return f"Bonus dzienny · indeks {index}, {status} {eta}"
        return f"Bonus dzienny: indeks {index}, dostępność odbioru niepotwierdzona"
    if op == "incidents" or (module == "IncidentManager" and result == "observed"):
        count = value("incident_count", d["incident_count"], zone)
        free = value("usable", d["usable"], zone)
        busy = value("incident_workers", d.get("incident_workers"), zone)
        return f"Incydenty: {count}, wysłano {busy}, po rezerwie {free}. Tylko odczyt."
    if op == "startup" and result == "no_valid_accounts":
        return "Żadne konto nie przeszło walidacji. Popraw pliki kont i uruchom usługę ponownie."
    if module == "http":
        if result == "response":
            method = d.get("method", "")
            return f"{method} {op} → {d['status']}{elapsed}".strip()
        if result == "declined":
            return f"{action.capitalize()}: {reason}"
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
            extra = "".join(
                f", {label} {d[key]}"
                for key, label in (
                    ("wonder_workers", "przy cudzie świata"),
                    ("away_workers", "poza budynkami miasta"),
                )
                if d.get(key)
            )
            return people(d["free"], d["assigned_count"]) + extra
        return f"Pracownicy: brak danych ({reason})"
    if op == "queue" and result == "decoded":
        return queue(d, zone)
    if op == "inventory" and result in {"decoded", "unavailable"}:
        if result == "unavailable":
            return "Magazyn: brak danych"
        food, coins, gems = (value(k, d["balances"][k], zone) for k in ("food", "coins", "premium"))
        return f"Magazyn: żywność {food}, monety {coins}, klejnoty {gems} (salda: {d['inventory_count']})"
    if (
        module == "tasks"
        and op in {"collect", "collect_sale", "collect_units", "collect_wonder"}
        and result == "confirmed"
    ):
        return f"Zebrano: {value('gained', d['gained'], zone)}{elapsed}"
    if op == "market" and result == "analyzed":
        parts = [
            f"Handel: żetony {value('tokens_now', d['tokens_now'], zone)}, wolni handlarze "
            f"{d['traders']}, wolne miejsca {d['slots_open']}"
        ]
        if d["buy"]:
            goods = ", ".join(f"{k} {v}" for k, v in d["buy"].items())
            why = f" ({pl.RESULTS[d['no_buy']]})" if d["no_buy"] else ""
            parts.append(f"Do kupienia: {goods}{why}")
        for item, amount in d["spare"].items():
            why = d["no_sale"] and pl.RESULTS[d["no_sale"]]
            if d["no_sale"] == "too_little":
                why += f", sprzedaję od {d['least']} szt."
            parts.append(f"Największa nadwyżka: {item} {amount}" + (f" ({why})" if why else ""))
        return ". ".join(parts)
    if op in {"sell", "buy"} and result in {"started", "simulated", "observed"}:
        prefix = {"simulated": "Symulacja", "observed": "Obserwacja", "started": "Wysyłam"}[result]
        if op == "sell":
            return f"{prefix} · Wystawiam na sprzedaż {d['target']} × {d['quantity']}"
        price = value("cost", d.get("cost", {}), zone)
        return f"{prefix} · Kupuję {d['target']} × {d['quantity']}, najwyżej {price}"
    if op in {"sell", "buy"} and result == "confirmed":
        if op == "sell":
            return f"Oferta sprzedaży wystawiona{elapsed}"
        return f"Kupiono: {value('gained', d['gained'], zone)}{elapsed}"
    if op == "produce" and result in {"started", "simulated", "observed"} and d.get("duration"):
        label = "Start farmy" if d["workers"] else "Uzupełnienie kolejki"
        prefix = {"simulated": "Symulacja", "observed": "Obserwacja", "started": "Wysyłam"}[result]
        seconds = d["duration"]
        length = f"{seconds // 60} min" if seconds % 60 == 0 else f"{seconds} s"
        estimate = f", p.{d['level_now']}, ~{d['quantity']} szt." if d.get("quantity") else ""
        return f"{prefix} · {label}, {length}{estimate}, nowi pracownicy {d['workers']}"
    if op == "produce" and result == "confirmed" and d.get("end"):
        return f"Potwierdzono zlecenie, przewidywany koniec o {short_time(d['end'], zone)}"
    if op == "train" and result in {"started", "simulated", "observed"} and d.get("quantity"):
        return f"{outcome.capitalize()} · {d['target']} × {d['quantity']}, {d['workers']} os., {value('cost', d.get('cost', {}), zone)}"
    if op == "changes":
        parts = []
        if "worker_change" in d:
            before, after = d["worker_change"]
            parts.append(f"pracownicy {before} → {after}")
        for field, label in (
            ("level_changes", "zmiany poziomu budynków"),
            ("slots_changes", "zmiany pojemności kolejek"),
            ("balance_changes", "zmienione salda"),
        ):
            if field in d:
                parts.append(f"{label} {d[field]}")
        return "Zmiany od ostatniego odczytu: " + ", ".join(parts)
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
        if d["reason"] == "workers" and "reserve" in d:
            free = value("available", d["available"], zone)
            if d.get("variants", 0) > 1:
                return (
                    f"Pominięto · warianty {d['variants']}, farmy {d['buildings']}. "
                    f"Wolni {free}, potrzeba {d['required']} + rezerwa {d['reserve']}"
                )
            return f"Pominięto: wolni {free}, potrzeba {d['required']} + rezerwa {d['reserve']}"
        if d["reason"] == "empty_priority":
            return f"Pominięto: puste {pl.OPTIONS[d['selection']]}. Wpisz AUTO lub listę celów."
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
