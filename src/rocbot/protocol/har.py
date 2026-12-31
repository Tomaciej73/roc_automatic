"""Czytelny zapis nagrania HAR z nazwami pól. Działa lokalnie i nie łączy się z grą.

Tokeny, adresy e-mail, kody sesji i zapytania w adresach URL są zawsze ukryte. Nicki, numery
graczy, nazwy sojuszy i komunikaty serwera zastępują stałe numery, na przykład <ukryto-3>.
Pokazuje je dopiero --nazwy. Wynik nadal opisuje konto, więc nie dodawaj go do repozytorium.
"""

import argparse
import base64
import json
import re
import struct
from collections import Counter
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from rocbot.protocol.schema import Schema, load
from rocbot.validation import ProtocolError

BROKEN = (
    ProtocolError,
    ValueError,
    KeyError,
    TypeError,
    AttributeError,
    OverflowError,
    struct.error,
)
# Strona startowa gry, bez wiadomości protobuf.
STATIC = "/game/loading-process"
SECRET = re.compile(
    r"""token|session|password|secret|signature|payload|idfv|mail|controllerid|jwt
    |authorization|cookie|credential|api_?key""",
    re.I | re.X,
)
# Sekrety w treści napisów. Portal zwraca token logowania w zapytaniu adresu redirectUrl.
INSIDE = (
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "<ukryto>"),
    (re.compile(r"\beyJ[\w-]{8,}\.[\w-]+\.[\w-]*"), "<ukryto>"),
    (re.compile(r"((?:https?|wss?)://[^\s?#\\\"'<>]*)[?#][^\s\\\"'<>]+", re.I), r"\1?<ukryto>"),
    (re.compile(r"([?#&][\w.%\[\]-]+=)[^\s?#&\\\"'<>]+"), r"\1<ukryto>"),
)
# Wzorzec dostaje "Wiadomość.pole". Pola id, name i description bywają techniczne, na przykład
# City_Capital, dlatego zakrywamy je tylko w wiadomościach o ludziach i sojuszach.
PERSON = re.compile(
    r"""(player|alliance|owner|account|friend|user)_?ids?$ | collected_by$
    | \.(username|(display|player|new|alliance)_?name|nickname|(sanitized_)?text)$
    | \.(search(_term)?|errorMessage|clientMessage|stackTrace)$
    | (PlayerId|PlayerScore|AllianceScore|RecentMembers)Entry\.key$
    | ^(AffrontWarningNotificationDTO|ServerMessageResponse)\.message$
    | ^PlayerEncountersBattleDTO\.(attacker|defender)_id$
    | ^PushNotificationRegistrationRequest\.(client_id|device_name|user_agent)$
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
    # Ta lista miesza numery gracza i incydentu, więc nie może trafić do wspólnej numeracji.
    if field == "mergedSeeds":
        return "mixed"
    return "person" if PERSON.search(f"{message}.{field}") else None


class Mask:
    """Zakrywa sekrety i nadaje ludziom numery wspólne dla całego nagrania."""

    def __init__(self, names=False):
        self.names, self.people = names, {}

    def __call__(self, message, field, value):
        kind = private(message, field)
        if kind == "secret" and value:
            return "<ukryto>"
        if isinstance(value, str):
            for pattern, cover in INSIDE:
                value = pattern.sub(cover, value)
        if not kind or not value or self.names or isinstance(value, dict | list):
            return value
        if kind == "mixed":
            return "<ukryto>"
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
    if isinstance(value, str) and value[:1] in ("{", "["):
        return body(value, hide)
    return value


def body(text, hide):
    """Treść JSON. Z innego tekstu zostaje długość, bo może to być sam token."""
    try:
        data = json.loads(text) if text else None
    except ValueError:
        data = text
    return f"{len(text)} zn." if isinstance(data, str) else clean(data, hide)


def read_content(entry):
    content = entry["response"]["content"]
    if content["mimeType"].split(";")[0].strip().lower() != "application/x-protobuf":
        raise ProtocolError("decode_failed")
    if content.get("encoding") == "base64":
        return base64.b64decode(content["text"], validate=True)
    return content["text"].encode("latin1")


def envelope(raw, book):
    """Lista wiadomości serwera i ewentualna odmowa z opisem."""
    reply = book.decode("WrappedResponse", raw)
    if "errorType" in reply:
        reply["errorType"] = str(reply["errorType"]).removeprefix("SoftErrorType_")
    return {"response": reply.pop("content", []), **reply}


def sent(entry, path, book):
    text = (entry["request"].get("postData") or {}).get("text") or ""
    if name := book.endpoints.get(path, {}).get("request"):
        return {"request": {"@type": name, **book.decode(name, text.encode("latin1"))}}
    if path.startswith("/game/") and path not in book.endpoints and path != STATIC:
        book.unknown[path] += 1
    return {"request": body(text, book.hide)} if text else {}


def received(entry, path, book):
    content = entry["response"]["content"]
    if "protobuf" in (content.get("mimeType") or ""):
        return envelope(read_content(entry), book)
    return {"response": body(content.get("text"), book.hide)}


def http(entry, path, book):
    """Status i żądanie zostają także wtedy, gdy odpowiedzi nie da się odczytać."""
    row = dict(
        time=entry["startedDateTime"],
        method=entry["request"]["method"],
        status=entry["response"]["status"],
    )
    for part in (sent, received):
        try:
            row |= part(entry, path, book)
        except BROKEN:
            row["error"] = "decode_failed"
    return row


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


def socket(message, book):
    """Zdarzenia gry i czat. Rozmowy należą do innych graczy, więc zostaje sam rodzaj ramki."""
    time = datetime.fromtimestamp(message["time"], UTC).isoformat(timespec="milliseconds")
    row = dict(time=time.replace("+00:00", "Z"), direction=message["type"])
    try:
        text = message["data"]
        if message.get("opcode") == 2:
            text = base64.b64decode(text).decode("utf-8")
        for command, headers, content in frames(text):
            plugin, method, topic = (
                headers.get(f"x-socketserver-{key}", "") for key in ("plugin", "method", "topic")
            )
            # Dalsza część tematu to numer sojuszu.
            frame = dict(command=command, plugin=plugin, method=method, topic=topic.split("-")[0])
            if plugin == "events" and content:
                # Ta sama koperta co w odpowiedzi HTTP, zapisana jako tekst w JSON.
                frame |= envelope(json.loads(content)["serialized"].encode("latin1"), book)
            yield row | frame
    except BROKEN:
        yield row | {"error": "decode_failed"}


def describe(entry, book):
    """Wiersze jednego wpisu nagrania. Ruch spoza serwerów gry nie daje żadnego."""
    url = urlsplit(entry["request"]["url"])
    if not (url.hostname or "").endswith(".riseofcultures.com"):
        return
    place = dict(host=url.hostname, path=url.path)
    messages = entry.get("_webSocketMessages")
    if messages is None:
        yield place | http(entry, url.path, book)
    for message in messages or []:
        yield from (place | row for row in socket(message, book))


def entries(path):
    with path.open(encoding="utf-8-sig") as src:
        return json.load(src)["log"]["entries"]


def versions(content):
    """Wersje klienta z nagłówków żądań. Zwykle jest jedna."""
    found = {
        header["value"]
        for entry in content
        for header in entry["request"]["headers"]
        if header["name"].lower() == "x-clientversion"
    }
    return {value for value in found if re.fullmatch(r"\d+(\.\d+){1,3}", value)}


def rows(path, names=False):
    """Wiersze nagrania i schemat, którym je odczytano."""
    content = entries(path)
    used = versions(content)
    known = [version for version in sorted(used, reverse=True) if load(version)]
    book = Schema(load(*known[:1]), Mask(names))
    book.unknown.update(f"klient {version}" for version in used - {book.client})
    found = [
        {"entry": number, **row}
        for number, entry in enumerate(content)
        for row in describe(entry, book)
    ]
    return book.hide.sweep(found), book


def line(row):
    reply, request = row.get("response"), row.get("request")
    items = reply if isinstance(reply, list) else []
    kinds = Counter(item["@type"] for item in items if isinstance(item, dict) and "@type" in item)
    text = ", ".join(name + (f" ×{n}" if n > 1 else "") for name, n in kinds.most_common(5))
    if len(kinds) > 5:
        text += f" i {len(kinds) - 5} innych typów"
    title = request.get("@type") if isinstance(request, dict) else request
    if "direction" in row:
        title = " ".join(filter(None, map(row.get, ("direction", "command", "plugin", "method"))))
    status = row.get("status", "gniazdo")
    for failure in filter(None, map(row.get, ("errorType", "error"))):
        status = f"{status} {failure}"
    return f"{row['entry']:>4}  {status}  {row['path']}  {title or '—'} → {text or '—'}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("har", type=Path)
    parser.add_argument("-o", "--wynik", type=Path, help="zapisz pełną treść jako JSON")
    parser.add_argument("--wpis", type=int, help="pokaż lub zapisz pełną treść jednego wpisu")
    parser.add_argument("--nazwy", action="store_true", help="pokaż nicki i komunikaty serwera")
    args = parser.parse_args()
    try:
        found, book = rows(args.har, args.nazwy)
    except (OSError, *BROKEN) as exc:
        print(f"Nie udało się odczytać nagrania ({type(exc).__name__}).")
        return 2
    if args.wpis is not None:
        found = [row for row in found if row["entry"] == args.wpis]
    if args.wynik:
        args.wynik.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Zapisano {len(found)} wpisów w {args.wynik}")
    elif args.wpis is not None:
        print(json.dumps(found, ensure_ascii=False, indent=2))
    else:
        for row in found:
            if row["path"] != STATIC:
                print(line(row))
    if book.unknown:
        print(f"Poza schematem {book.client}: " + ", ".join(sorted(book.unknown)))
        print("Gra ma nowszą wersję albo nową wiadomość. Odtwórz schemat z tego nagrania:")
        print("python -m rocbot.protocol.extract <nagranie.har>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
