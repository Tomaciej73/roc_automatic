"""Czytelny zapis nagrania HAR z nazwami pól. Działa lokalnie i nie łączy się z grą.

Tokeny, adresy e-mail i kody sesji są zawsze ukryte. Nicki, numery graczy i nazwy sojuszy
zastępują stałe numery, na przykład <ukryto-3>. Pokazuje je dopiero --nazwy. Wynik nadal
opisuje konto, więc nie dodawaj go do repozytorium.
"""

import argparse
import base64
import json
import re
from collections import Counter
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from rocbot.har import read_content
from rocbot.protocol.schema import schema
from rocbot.validation import ProtocolError

SECRET = re.compile(r"token|session|password|secret|signature|payload|idfv|mail|controllerid", re.I)
# Wzorzec dostaje "Wiadomość.pole". Pola id, name i description bywają techniczne, na przykład
# City_Capital, dlatego zakrywamy je tylko w wiadomościach o ludziach i sojuszach.
PERSON = re.compile(
    r"""(player|alliance|owner|account)_?ids?$ | collected_by$ | \.mergedSeeds$
    | \.(username|display_?name|nickname|alliance_name|text)$
    | (PlayerId|PlayerScore|AllianceScore|RecentMembers)Entry\.key$
    | ^(konto|AllianceChangeSettingsRequest|AlliancePlayerDTO|AllianceRankDTO|AllianceSettingsDTO
        |ChangeLayoutNameRequest|InboxAllianceDTO|PlayerDTO|PlayerDetailsDTO|PlayerInfoDTO
        |PlayerRankDTO|TreasureHuntDonationDTO|TreasureHuntGroupRankingDTO
        |TreasureHuntPlayerRankDTO|WonderLayoutDTO)\.(id|name|description)$""",
    re.I | re.X,
)


@cache
def private(message, field):
    if SECRET.search(field):
        return "secret"
    return "person" if PERSON.search(f"{message}.{field}") else None


class Mask:
    """Zakrywa sekrety i nadaje ludziom numery wspólne dla całego nagrania."""

    def __init__(self, names=False):
        self.names, self.people = names, {}

    def __call__(self, message, field, value):
        kind = private(message, field)
        if not kind or not value:
            return value
        if kind == "secret":
            return "<ukryto>"
        if self.names or isinstance(value, dict | list):
            return value
        return self.people.setdefault(str(value), f"<ukryto-{len(self.people) + 1}>")

    def sweep(self, value):
        """Numer gracza bywa też w polach, których nazwa tego nie zdradza."""
        if isinstance(value, dict):
            return {self.sweep(key): self.sweep(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.sweep(item) for item in value]
        # Krótkie wartości mogłyby się przypadkiem pokrywać ze zwykłą ilością.
        return self.people.get(str(value), value) if len(str(value)) > 5 else value


def clean(value, hide, key=""):
    """Odpowiedzi JSON z /core/api nie mają schematu, zostają same nazwy kluczy."""
    value = hide("konto", key, value)
    if isinstance(value, dict):
        return {name: clean(item, hide, name) for name, item in value.items()}
    if isinstance(value, list):
        return [clean(item, hide, key) for item in value]
    return value


def body(text, hide):
    try:
        return clean(json.loads(text), hide) if text else None
    except ValueError:
        return f"{len(text)} zn."


def envelope(raw, hide):
    """Lista wiadomości serwera i ewentualna odmowa z opisem."""
    reply = schema().envelope(raw, hide)
    return {"response": reply.pop("content")} | {k: v for k, v in reply.items() if v}


def http(entry, path, hide):
    request, content = entry["request"], entry["response"]["content"]
    row = dict(
        time=entry["startedDateTime"], method=request["method"], status=entry["response"]["status"]
    )
    text = (request.get("postData") or {}).get("text") or ""
    if "protobuf" in (content.get("mimeType") or ""):
        if name := schema().endpoints.get(path, {}).get("request"):
            sent = schema().decode(name, text.encode("latin1"), hide)
            row["request"] = {"@type": name, **sent}
        yield row | envelope(read_content(entry), hide)
    else:
        yield row | dict(request=body(text, hide), response=body(content.get("text"), hide))


def frames(text):
    """Ramki STOMP z jednej wiadomości gniazda. Sam pusty wiersz tylko podtrzymuje połączenie."""
    for frame in text.split("\0"):
        head, *rest = re.split(r"\r?\n\r?\n", frame.lstrip("\r\n"), maxsplit=1)
        if head:
            command, *lines = head.splitlines()
            if not re.fullmatch(r"[A-Z]+", command):
                raise ProtocolError("socket_frame")
            headers = (row.partition(":") for row in lines)
            yield command, {name.lower(): value for name, _, value in headers}, "".join(rest)


def socket(message, hide):
    """Zdarzenia gry i czat. Rozmowy należą do innych graczy, więc zostaje sam rodzaj ramki."""
    text = message["data"]
    if message.get("opcode") == 2:
        text = base64.b64decode(text).decode("utf-8")
    time = datetime.fromtimestamp(message["time"], UTC).isoformat(timespec="milliseconds")
    for command, headers, content in frames(text):
        plugin, method, topic = (
            headers.get(f"x-socketserver-{key}", "") for key in ("plugin", "method", "topic")
        )
        row = dict(time=time.replace("+00:00", "Z"), direction=message["type"], command=command)
        # Dalsza część tematu to numer sojuszu.
        row |= dict(plugin=plugin, method=method, topic=topic.partition("-")[0])
        if plugin == "events" and content:
            # Ta sama koperta co w odpowiedzi HTTP, zapisana jako tekst w JSON.
            row |= envelope(json.loads(content)["serialized"].encode("latin1"), hide)
        yield row


def describe(entry, hide):
    """Wiersze jednego wpisu nagrania. Ruch spoza serwerów gry nie daje żadnego."""
    url = urlsplit(entry["request"]["url"])
    if not (url.hostname or "").endswith(".riseofcultures.com"):
        return
    place = dict(host=url.hostname, path=url.path)
    messages = entry.get("_webSocketMessages")
    parts = (
        [http(entry, url.path, hide)] if messages is None else [socket(m, hide) for m in messages]
    )
    for part in parts:
        try:
            yield from [place | row for row in part]
        except ProtocolError, ValueError, KeyError, OverflowError:
            yield place | {"error": "decode_failed"}


def rows(path, names=False):
    with path.open(encoding="utf-8-sig") as src:
        entries = json.load(src)["log"]["entries"]
    hide = Mask(names)
    return hide.sweep(
        [
            {"entry": number, **row}
            for number, entry in enumerate(entries)
            for row in describe(entry, hide)
        ]
    )


def line(row):
    kinds = Counter(item["@type"] for item in row.get("response") or [] if "@type" in item)
    reply = ", ".join(name + (f" ×{n}" if n > 1 else "") for name, n in kinds.most_common(5))
    if len(kinds) > 5:
        reply += f" i {len(kinds) - 5} innych typów"
    request = row.get("request")
    sent = request.get("@type", "—") if isinstance(request, dict) else "—"
    if "command" in row:
        sent = " ".join(filter(None, map(row.get, ("direction", "command", "plugin", "method"))))
    status = row.get("status") or ("gniazdo" if "command" in row else "?")
    if failure := row.get("errorType") or row.get("error"):
        status = f"{status} {failure}"
    return f"{row['entry']:>4}  {status}  {row['path']}  {sent} → {reply or '—'}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("har", type=Path)
    parser.add_argument("-o", "--wynik", type=Path, help="zapisz pełną treść jako JSON")
    parser.add_argument("--wpis", type=int, help="pokaż pełną treść jednego wpisu")
    parser.add_argument("--nazwy", action="store_true", help="pokaż nicki i nazwy sojuszy")
    args = parser.parse_args()
    try:
        found = rows(args.har, args.nazwy)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Nie udało się odczytać nagrania ({type(exc).__name__}).")
        return 2
    if args.wpis is not None:
        found = [row for row in found if row["entry"] == args.wpis]
        print(json.dumps(found, ensure_ascii=False, indent=2))
    elif args.wynik:
        args.wynik.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Zapisano {len(found)} wpisów w {args.wynik}")
    else:
        for row in found:
            if row["path"] != "/game/loading-process":
                print(line(row))
    if unknown := schema().unknown:
        # Nowe pole lub typ to znak, że gra ma nowszą wersję niż schemat.
        print(f"Poza schematem {schema().client}: " + ", ".join(sorted(unknown)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
