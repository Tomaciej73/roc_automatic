"""Dekoder nagrań, maskowanie i zgodność nazw pól ze schematem. Wszystkie dane są zmyślone."""

import base64
import json
import re
import struct
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace

import pytest

from rocbot.protocol import extract, har, names, proto
from rocbot.protocol.client import Module, archive
from rocbot.protocol.protobuf import encode, field
from rocbot.protocol.schema import NUMBERS, VERSION, Schema, load
from rocbot.validation import ProtocolError


@pytest.fixture
def book():
    return Schema(load())


def wrap(kind, body):
    return field(1, field(1, b"type.googleapis.com/" + kind.encode()) + field(2, body))


def recording(tmp_path, *entries):
    path = tmp_path / "test.har"
    path.write_text(json.dumps({"log": {"entries": entries}}), encoding="utf-8")
    return path


def call(path, sent, reply, status=200):
    return dict(
        startedDateTime="2026-12-31T10:00:00.000Z",
        request=dict(
            method="POST",
            url="https://eu2.riseofcultures.com" + path,
            headers=[{"name": "x-auth-token", "value": "tajny-token"}],
            postData=dict(text=sent.decode("latin1")),
        ),
        response=dict(
            status=status,
            content=dict(
                mimeType="application/x-protobuf",
                encoding="base64",
                text=base64.b64encode(reply).decode(),
            ),
        ),
    )


def test_decoder_names_fields_and_enums(book):
    worker = field(1, field(1, b"w-1")) + field(2, 1) + field(3, field(1, 4) + field(3, 7))
    worker += field(4, field(1, 1767175200) + field(2, 500_000_000))
    raw = field(1, 12) + field(2, field(1, field(1, b"w-0"))) + field(2, worker)
    assert book.decode("WorkersPush", raw) == {
        "city_id": 12,
        "workers": [
            {"id": {"value": "w-0"}},
            {
                "id": {"value": "w-1"},
                "type": "WorkerType_TRADING",
                "location": {"type": "WorkerLocationType_WONDER", "numeric_id": 7},
                "release_at": "2025-12-31T10:00:00.5Z",
            },
        ],
    }


def test_decoder_reads_numbers_lists_and_maps(book):
    decode = book.decode
    assert decode("HappinessChangeDTO", field(2, 2**64 - 20)) == {"change": -20}
    effect = field(1, 300) + b"\x11" + struct.pack("<d", 0.25)
    assert decode("HappinessEffectDTO", effect) == {"happiness": 300, "effect": 0.25}
    # Ta sama lista liczb w jednym polu i w osobnych polach.
    packed, separate = field(3, b"\x01\x96\x01"), field(3, 1) + field(3, 150)
    for raw in (packed, separate):
        assert decode("BattleLogEntryUnitAttack", raw)["targets"] == [1, 150]
    # Serwer pomija w mapie klucz i wartość równe zeru.
    progress = field(5, field(1, b"zadanie") + field(2, 3)) + field(5, field(1, b"nowe"))
    assert decode("QuestlineDTO", progress) == {"progress": {"zadanie": 3, "nowe": 0}}
    period = field(5, field(1, 90)) + field(6, field(1, 1) + field(2, 500_000_000))
    row = decode("ProductionComponentDTO", period)
    assert (row["duration"], row["min_collection_period"]) == (90, 1.5)


def test_decoder_reports_fields_outside_schema(book):
    raw = field(1, b"x") + field(99, 5) + field(99, 6) + field(98, b"abc")
    assert book.decode("UUID", raw) == {"value": "x", "?99": [5, 6], "?98": ["3 B"]}
    assert har.envelope(wrap("NowyTypDTO", b"abc") + field(1, b""), book)["response"] == [
        {"@type": "NowyTypDTO", "?": "3 B"},
        {"@type": ""},
    ]
    assert book.unknown.keys() == {"UUID.99", "UUID.98", "NowyTypDTO"}


@pytest.mark.parametrize(
    "message, raw, expected, unknown",
    [
        ("ProductionDTO", field(14, b"hello"), {"?14": ["5 B"]}, "ProductionDTO.14"),
        ("QuestlineDTO", field(5, 7), {"?5": [7]}, "QuestlineDTO.5"),
        ("UUID", field(1, 7), {"?1": [7]}, "UUID.1"),
        ("HappinessEffectDTO", b"\x15" + bytes(4), {"?2": ["4 B"]}, "HappinessEffectDTO.2"),
        ("WorkerDTO", field(2, 77), {"type": 77}, "WorkerType 77"),
    ],
)
def test_changed_field_type_is_not_guessed(book, message, raw, expected, unknown):
    assert book.decode(message, raw) == expected and list(book.unknown) == [unknown]


def test_every_kind_of_number_is_supported():
    """Obecna gra nie używa części typów. Nowa wersja może zacząć, a błąd dałby fałszywe liczby."""
    kinds = ["sint32", "sint64", "fixed32", "sfixed32", "fixed64", "sfixed64", "uint32", "bool"]
    fields = {str(number): [kind, kind] for number, kind in enumerate(kinds, 1)}
    fields["9"] = ["states", "State", "repeated"]
    data = dict(client="1", endpoints={}, messages={"A": fields}, enums={"State": {"1": "ON"}})
    raw = field(1, 3) + field(2, 4)
    for number, layout, value in ((3, "<I", 7), (4, "<i", -7), (5, "<Q", 8), (6, "<q", -8)):
        wire = 5 if struct.calcsize(layout) == 4 else 1
        raw += bytes([number << 3 | wire]) + struct.pack(layout, value)
    raw += field(7, 9) + field(8, 1) + field(9, b"\x01\x02")
    small = Schema(data)
    assert list(small.decode("A", raw).values()) == [-2, 2, 7, -7, 8, -8, 9, True, ["ON", 2]]
    assert dict(small.unknown) == {"State 2": 1}


def test_cut_list_is_an_error(book):
    with pytest.raises(ProtocolError):
        book.decode("BattleLogEntryUnitAttack", field(3, b"\x01\x80"))


def test_recording_shows_refusals_and_hides_people(tmp_path):
    player = field(1, 900100) + field(2, b"Nick")
    joined = wrap("ChatJoinedMessage", field(1, player))
    login = wrap("SocketLoginResponse", field(1, b"wss://x") + field(2, b"jwt"))
    # Numer gracza powtarza się w polu, którego nazwa o tym nie mówi.
    worker = wrap("WorkersPush", field(1, 900100))
    refused = field(names.WrappedResponse.ERROR_TYPE, 1344618096)
    refused += field(names.WrappedResponse.ERROR_MESSAGE, b"Nick nie ma miejsca")
    broken = call("/game/startup", b"", b"\x0a\xff")
    foreign = call("/game/startup", b"", joined)
    foreign["request"]["url"] = "https://example.org/game/startup"
    path = recording(
        tmp_path,
        call("/game/startup", b"", joined + login),
        foreign,
        call("/game/production/queue", field(1, field(1, 5)), refused, 202),
        call("/game/startup", b"", worker),
        broken,
    )
    (first, refusal, repeated, failed), _ = har.rows(path)
    assert first["response"] == [
        {"@type": "ChatJoinedMessage", "player": {"id": "<ukryto-1>", "name": "<ukryto-2>"}},
        {"@type": "SocketLoginResponse", "url": "wss://x", "token": "<ukryto>"},
    ]
    assert (refusal["entry"], refusal["status"]) == (2, 202)
    assert refusal["errorType"] == "PRODUCTION_NO_FREE_PRODUCTION_SLOT"
    assert refusal["request"] == {
        "@type": "ProductionQueueMultipleRequest",
        "started_at": "1970-01-01T00:00:05Z",
    }
    assert "Nick" not in json.dumps(refusal)
    assert repeated["response"][0]["city_id"] == "<ukryto-1>"
    assert failed["error"] == "decode_failed"
    open_names, _ = har.rows(path, names=True)
    assert open_names[1]["errorMessage"] == "Nick nie ma miejsca"
    assert open_names[0]["response"][0]["player"] == {"id": 900100, "name": "Nick"}
    assert "jwt" not in json.dumps(open_names) and "tajny-token" not in json.dumps(open_names)
    assert "202 PRODUCTION_NO_FREE_PRODUCTION_SLOT" in har.line(refusal)


def test_unreadable_reply_keeps_status_and_request(tmp_path):
    queue = field(1, field(1, 5))
    gateway = call("/game/production/queue", queue, b"", 502)
    gateway["response"]["content"] = dict(mimeType="text/html", text="<html>Bad Gateway</html>")
    unsaved = call("/game/production/queue", queue, b"")
    del unsaved["response"]["content"]["text"]
    odd = call("/game/production/queue", b"", wrap("WorkersPush", field(1, 200)))
    odd["request"]["postData"]["text"] = "\u0105"
    path = recording(
        tmp_path, gateway, unsaved, odd, call("/game/startup", b"", wrap("UUID", field(1, b"x")))
    )
    (page, empty, reply, good), _ = har.rows(path)
    for row in (page, empty):
        assert row["request"]["started_at"] == "1970-01-01T00:00:05Z"
    assert (page["status"], page["response"]) == (502, "24 zn.")
    assert (empty["status"], empty["error"]) == (200, "no_content")
    assert reply["response"][0]["city_id"] == 200 and reply["error"] == "decode_failed"
    assert good["response"] == [{"@type": "UUID", "value": "x"}] and "error" not in good
    assert "502" in har.line(page) and "ProductionQueueMultipleRequest" in har.line(page)


@pytest.mark.parametrize("content", ["[1]", "null", "5", '{"serialized": null}', None])
def test_malformed_frame_does_not_hide_the_rest(tmp_path, content):
    head = "MESSAGE\nX-SocketServer-Plugin:events\n\n"
    data = None if content is None else head + content + "\0"
    entry = call("/ws/stomp", b"", b"")
    entry |= dict(_webSocketMessages=[dict(type="receive", time=1767175200, opcode=1, data=data)])
    unread = call("/game/startup", b"", b"")
    unread["response"]["content"]["text"] = None
    plain = call("/game/startup", b"", b"")
    plain["response"]["content"] = dict(mimeType="application/x-protobuf", text=None)
    good = call("/game/startup", b"", wrap("UUID", field(1, b"x")))
    (*broken, last), _ = har.rows(recording(tmp_path, entry, unread, plain, good))
    assert [row["error"] for row in broken] == ["decode_failed", "no_content", "no_content"]
    assert last["response"] == [{"@type": "UUID", "value": "x"}]


def test_malformed_entry_does_not_hide_the_rest(tmp_path):
    good = call("/game/startup", b"", wrap("UUID", field(1, b"x")))
    bare, address, status, deep = (call("/game/startup", b"", b"") for _ in range(4))
    del bare["request"]["headers"], bare["startedDateTime"]
    address["request"]["url"] = "https://[x/"
    del status["response"]["status"]
    deep["response"]["content"] = dict(mimeType="application/json", text="[" * 100_000)
    entry = call("/ws/stomp", b"", b"")
    times = (dict(type="receive", opcode=1, data="\n") | extra for extra in ({}, {"time": None}))
    entry |= dict(_webSocketMessages=list(times))
    rows, _ = har.rows(recording(tmp_path, bare, address, status, deep, entry, good))
    (*broken, last) = rows
    assert [row["entry"] for row in rows] == [0, 1, 2, 3, 4, 4, 5]
    assert [row["error"] for row in broken] == ["decode_failed"] * 6
    assert last["response"] == [{"@type": "UUID", "value": "x"}]
    assert [har.line(row).split()[1] for row in broken[:5:4]] == ["?", "gniazdo"]


def test_damaged_and_preflight_entries(tmp_path, monkeypatch, capsys):
    raw = wrap("HappinessChangeDTO", field(2, 2**64 - 20))
    polish = wrap("PlayerDTO", field(2, "Zażółć".encode()))
    entries = [call("/game/startup", b"", data) for data in (raw, raw, polish)]
    protobuf = "application/x-protobuf"
    entries[1]["response"]["content"] = dict(mimeType=protobuf, text=raw.decode(errors="replace"))
    entries[2]["response"]["content"] = dict(mimeType=protobuf, text=polish.decode())
    entries.append(call("/game/startup", b"", b""))
    entries[3]["request"]["method"] = "OPTIONS"
    path = recording(tmp_path, *entries)
    found, _ = har.rows(path)
    assert [row.get("error") for row in found] == [None, "damaged", None]
    monkeypatch.setattr("sys.argv", ["har", str(path)])
    assert har.main() == 0 and "Uszkodzone odpowiedzi: 1." in capsys.readouterr().out


def test_unknown_address_is_reported_without_request_body(tmp_path):
    known = ("/game/startup", "/game/loading-process", "/core/api/x")
    entries = [call(path, b"", wrap("UUID", b"")) for path in (*known, "/game/nowosc")]
    entries.append(call("/game/nowosc/jan@example.org", b"", b""))
    _, book = har.rows(recording(tmp_path, *entries))
    assert list(book.unknown) == ["/game/nowosc", "/game/nowosc/<ukryto>"]


def test_newer_client_is_reported(tmp_path):
    entry = call("/game/nowosc", b"\x08\x01", wrap("UUID", b""))
    entry["request"]["headers"] += [dict(name="X-ClientVersion", value="1.999.0")]
    (row,), book = har.rows(recording(tmp_path, entry))
    assert row["request"] == "2 zn." and book.client == VERSION
    assert book.unknown.keys() == {"klient 1.999.0", "/game/nowosc"}


def test_incident_number_stays_visible(tmp_path):
    """Lista mergedSeeds zawiera numer gracza i numer incydentu, więc nie służy do numeracji osób."""
    seeds = field(2, encode(900100) + encode(700200))
    path = recording(tmp_path, call("/game/startup", b"", wrap("RandomSeedInfoDTO", seeds)))
    assert har.rows(path)[0][0]["response"][0]["mergedSeeds"] == ["<ukryto>"] * 2
    solve = wrap("RandomSeedInfoDTO", seeds) + wrap("IncidentDTO", field(1, 700200))
    (row,), _ = har.rows(recording(tmp_path, call("/game/startup", b"", solve)))
    assert row["response"][1]["id"] == 700200


def test_json_answers_hide_account_data():
    text = json.dumps(
        dict(
            sessionId="s-1",
            accountId=900100,
            worldId=2,
            meta=dict(playerName="Nick", device="PC", deviceName="Laptop Jana", cents=999),
            url="https://eu2.riseofcultures.com/",
            info="Napisz do gracz@example.org",
            nested=json.dumps(dict(jwt="tajny", ok=True)),
            players={"jan@x.pl": 1, "ola@x.pl": 2, "900100": 3, "Jan K.": 4},
        )
    )
    assert har.body(text, har.Mask()) == dict(
        sessionId="<ukryto>",
        accountId="<ukryto-1>",
        worldId=2,
        meta=dict(playerName="<ukryto-2>", device="PC", deviceName="<ukryto>", cents=999),
        url="https://eu2.riseofcultures.com/",
        info="<ukryto>",
        nested=dict(jwt="<ukryto>", ok=True),
        players={"<ukryto-3>": 1, "<ukryto-4>": 2, "<ukryto-1>": 3, "<ukryto-5>": 4},
    )
    shown = har.body(text, har.Mask(names=True))
    assert shown["info"] == "Napisz do <ukryto>" and shown["meta"]["deviceName"] == "Laptop Jana"
    assert list(shown["players"])[2:] == ["900100", "Jan K."] and "@" not in str(shown)
    assert har.body("to nie jest JSON", har.Mask()) == "16 zn."
    assert har.body('"sam-token"', har.Mask()) == "11 zn."


def portal(path, data):
    entry = call(path, b"", b"")
    entry["request"]["url"] = "https://eu-play.riseofcultures.com" + path
    entry["response"]["content"] = dict(mimeType="application/json", text=json.dumps(data))
    return entry


@pytest.mark.parametrize("names_shown", [False, True])
def test_tokens_inside_texts_are_hidden(tmp_path, names_shown):
    """Portal zwraca token logowania w adresie, więc nazwa pola go nie zdradza."""
    data = dict(
        redirectUrl="https://eu0.riseofcultures.com/?token=tajny-1&x=1",
        next="/play?tajny-2",
        socket="Połącz z wss://eu2.riseofcultures.com/ws#tajny-3 teraz",
        note="eyJhbGciOiJub25l.eyJzdWIiOiIxIn0.tajny-4",
        form="token=tajny-5&x=1",
        header="Bearer tajny-6",
        store="sid=tajny-7; Path=/",
        encoded="https%3A%2F%2Feu0.riseofcultures.com%2F%3Ftoken%3Dtajny-8",
        place="https://jan:tajny-9@example.org/x",
        text="Napisz do gracz@example.org",
        many=["session=tajny-10"],
        relative="?lang=pl&token=tajny-11",
    )
    keys = ("authorization", "passcode", "auth", "sid", "accessKey", "password", "refresh")
    data |= dict.fromkeys(keys, "tajny-12")
    # Ten sam JSON zapisany jako napis: zwykły, z odstępem, podwójny i ze znakami zakodowanymi.
    plain = json.dumps(data)
    coded = plain.replace("=", "\\u003d").replace("&", "\\u0026")
    nested = dict(plain=plain, space="\n " + plain, twice=json.dumps(plain), coded=coded)
    shop = wrap("BrowserShopUrlResponse", field(1, b"https://example.org/?session=tajny-13"))
    entries = (
        portal("/api/login?token=tajny-14", data | nested),
        portal("/confirm/jan@example.org/eyJhbGciOiJub25l.eyJzdWIiOiIxIn0.tajny-15", 1),
        call("/game/startup", b"", shop),
    )
    found, _ = har.rows(recording(tmp_path, *entries), names_shown)
    shown = json.dumps(found, ensure_ascii=False) + "".join(map(har.line, found))
    assert "tajny" not in shown and "gracz@" not in shown and "jan" not in shown
    reply, _, game = (row["response"] for row in found)
    assert game == [{"@type": "BrowserShopUrlResponse", "url": "https://example.org/?<ukryto>"}]
    assert found[1]["path"] == "/confirm/<ukryto>/<ukryto>"
    inner = [{key: reply[name][key] for key in data} for name in ("plain", "space", "coded")]
    assert inner == [{key: reply[key] for key in data}] * 3 and reply["twice"].endswith(" zn.")
    assert {reply[key] for key in keys} == {"<ukryto>"}
    visible = dict(
        redirectUrl="https://eu0.riseofcultures.com/?<ukryto>",
        next="/play?<ukryto>",
        socket="Połącz z wss://eu2.riseofcultures.com/ws?<ukryto> teraz",
        note="<ukryto>",
        form="token=<ukryto>&x=<ukryto>",
        header="Bearer <ukryto>",
        store="sid=<ukryto>; Path=/",
        encoded="https%3A%2F%2Feu0.riseofcultures.com%2F%3F<ukryto>",
        place="https://<ukryto>@example.org/x",
        text="Napisz do <ukryto>",
        many=["session=<ukryto>"],
        relative="?lang=<ukryto>&token=<ukryto>",
    )
    if not names_shown:
        # Bez schematu nieznany napis może należeć do gracza.
        visible = {key: "<ukryto>" for key in visible} | dict(many=["<ukryto>"])
        visible["text"] = reply["text"]
    assert {key: reply[key] for key in visible} == visible


def test_ordinary_texts_stay_readable():
    for text in (
        "Production2_Building_BronzeAge_Farm_Domestic_3",
        "Basic resources, Bearer of tidings",
        "trade_tokens",
        "City_Capital:12",
        "https://eu2-chat.riseofcultures.com/ws/stomp",
        "Czy to dobry wynik? Tak: 3/4",
    ):
        assert har.scrub(text) == text
    # Pole player_name w katalogu to zasady nazw, a nie nick.
    book = Schema(load(), har.Mask())
    rules = field(14, field(1, 5))
    assert book.decode("ConstantsDefinitionDTO", rules) == {"player_name": {"minLength": 5}}


def test_portal_names_and_numbers_are_hidden():
    data = dict(allianceName="Sojusz", userId=900100, user_id="900100", other=1)
    data |= dict(message="Gracz Jan nie istnieje", nick="Jan", errorCode="E_12", code="E_12")
    assert har.body(json.dumps(data), har.Mask()) == dict(
        allianceName="<ukryto-1>",
        userId="<ukryto-2>",
        user_id="<ukryto-2>",
        other=1,
        message="<ukryto>",
        nick="<ukryto>",
        errorCode="E_12",
        code="E_12",
    )
    assert har.body(json.dumps(data), har.Mask(names=True)) == data


def test_new_personal_fields_need_a_decision():
    """Nowe pole z nazwą gracza trzeba zakryć w PERSON albo dopisać tutaj jako techniczne."""
    technical = """button_text commander_name commander_names commander_names_used eventName
        context_definition_id event_name file_name friends_cap playerdb_selection text_loca_key
        player_portrait_definition_id player_portrait_frame_id player_portrait_id variable_name
        AllianceTechnologyDefinitionDTO.name CityDTO.name CommanderAbilityDTO.name
        CommanderDefinitionDTO.name ContinentDefinitionDTO.name FactionDefinitionDTO.name
        OriginComponentDTO.name OriginTraitDTO.name OtherCityDTO.name RegionDefinitionDTO.name
        TechnologyDefinitionDTO.name""".split()
    hint = re.compile("name|player|friend|(?<!re)search|text|nick", re.I)
    kinds = NUMBERS - {"bool"} | {"string"}
    found = {
        f"{message}.{label}"
        for message, fields in load()["messages"].items()
        for label, kind, *_ in fields.values()
        if kind in kinds and hint.search(label) and not har.private(message, label)
    }
    assert {name for name in found if not {name, name.split(".")[-1]} & set(technical)} == set()


def test_command_line(tmp_path, monkeypatch, capsys):
    entries = [call("/game/startup", b"", wrap("UUID", field(1, value))) for value in (b"a", b"b")]
    for value in (True, 5, [1, 2]):
        reply = call("/core/api/x", b"", b"")
        reply["response"]["content"] = dict(mimeType="application/json", text=json.dumps(value))
        entries.append(reply)
    entries.append(call(har.STATIC, b"", b""))
    path, target = recording(tmp_path, *entries), tmp_path / "wynik.json"

    def run(*args):
        monkeypatch.setattr("sys.argv", ["har", str(path), *args])
        return har.main(), capsys.readouterr().out

    code, text = run()
    assert code == 0 and text.count("UUID") == 2 and "Poza schematem" not in text
    assert har.STATIC not in text and len(text.splitlines()) == 5
    code, text = run("--wpis", "1")
    assert code == 0 and json.loads(text)[0]["response"] == [{"@type": "UUID", "value": "b"}]
    code, text = run("-o", str(tmp_path / "brak" / "wynik.json"))
    assert code == 2 and text.startswith("Nie udało się zapisać")
    # Po odświeżeniu strony Chrome eksportuje same adresy wcześniejszych wpisów.
    entries += [call(path, b"", b"") for path in ("/game/nowosc", "/core/api/account/play", "/")]
    for entry in (entries[0], *entries[-4:]):
        entry["response"]["content"] = dict(mimeType="application/x-protobuf")
    entries[-1]["response"]["content"] = dict(mimeType="text/html")
    recording(tmp_path, *entries)
    assert "Bez treści odpowiedzi: 3." in run()[1] and "Bez treści" not in text
    assert run("--wpis", "1", "-o", str(target))[0] == 0
    (row,) = json.loads(target.read_text(encoding="utf-8"))
    assert (row["entry"], row["response"]) == (1, [{"@type": "UUID", "value": "b"}])
    path.write_text("[]", encoding="utf-8")
    assert run() == (2, "Nie udało się odczytać nagrania (TypeError).\n")


def test_socket_frames(tmp_path):
    body = json.dumps(
        dict(type="SocketPush", serialized=wrap("WorkersPush", field(1, 200)).decode("latin1"))
    )
    head = "MESSAGE\nX-SocketServer-Plugin:{}\nX-SocketServer-Topic:alliance-900100\n"
    event = head.format("events") + "\n" + body + "\0"
    chat = head.format("chat") + "X-SocketServer-Method:send\r\n\r\n" + '{"message":"cześć"}\0'
    private = "MESSAGE\nX-SocketServer-Plugin:chat\nX-SocketServer-Topic:private.900100-1\n"
    private += "X-SocketServer-Method:Nick 900100\n\n\0"
    frames = [
        dict(type="send", time=1767175200.25, opcode=1, data="CONNECT\npasscode:jwt\n\n\0"),
        dict(type="receive", time=1767175201, opcode=1, data="\n"),
        dict(type="receive", time=1767175202, opcode=1, data=event),
        dict(
            type="receive",
            time=1767175203,
            opcode=2,
            data=base64.b64encode(chat.encode()).decode(),
        ),
        dict(type="receive", time=1767175204, opcode=1, data="tekst spoza STOMP"),
        dict(type="receive", time=1767175205, opcode=1, data=private),
    ]
    entry = call("/ws/stomp", b"", b"")
    entry |= dict(_webSocketMessages=frames)
    (connect, push, talk, other, whisper), _ = har.rows(recording(tmp_path, entry))
    assert (connect["time"], connect["command"]) == ("2025-12-31T10:00:00.250Z", "CONNECT")
    assert push["response"] == [{"@type": "WorkersPush", "city_id": 200}]
    assert (talk["plugin"], talk["method"], talk["topic"]) == ("chat", "send", "alliance")
    assert (other["time"], other["error"]) == ("2025-12-31T10:00:04.000Z", "decode_failed")
    assert (whisper["topic"], whisper["method"]) == ("private", "?")
    text = json.dumps([connect, push, talk, other, whisper], ensure_ascii=False)
    assert not any(secret in text for secret in ("jwt", "cześć", "900100", "spoza", "Nick"))
    assert "receive MESSAGE events → WorkersPush" in har.line(push)


def test_names_match_schema_and_code():
    """Po zmianie importów albo schematu uruchom python -m rocbot.protocol.extract."""
    package = Path(str(files("rocbot.protocol")))
    ((path, expected),) = extract.bindings(load(), package).items()
    assert path.read_text(encoding="utf-8") == expected


def test_shared_layouts_stay_equal():
    """Kod czyta te wiadomości wspólnie, więc numery i typy pól muszą pozostać zgodne."""
    messages = load()["messages"]
    entries = [["entries", "InventoryEntryDTO", "repeated"]]
    assert [messages[name]["1"] for name in ("InventoryDTO", "InventoryUpdateDTO")] == entries * 2
    for owner, row in (
        ("ResearchStateDTO", "TechnologyDTO"),
        ("CampaignStateDTO", "RegionDTO"),
        ("QuestlinesDTO", "QuestlineDTO"),
    ):
        assert messages[owner]["1"][1:] == [row, "repeated"]
        assert (
            messages[row]["2"] == ["definition_id", "string"] and messages[row]["3"][0] == "state"
        )
    stamp = "google.protobuf.Timestamp"
    for name in ("ChestEventDTO", "SeasonPassEventDTO"):
        assert messages[name]["3"] == ["end_at", stamp]
    for name in ("StartBattleRequest", "CompleteBattleWaveRequest", "FinishBattleRequest"):
        assert messages[name]["2"] == ["battle_id", "UUID"]
    for name in ("SolveIncidentRequest", "SyncIncidentRequest", "CollectIncidentRequest"):
        assert messages[name]["1"] == ["id", "int64"] and messages[name]["2"][1] == stamp


def descriptor(label=b"left"):
    """Opis pliku .proto z listą wartości, mapą, listą, polem optional i grupą oneof."""

    def item(name, number, kind, *, many=False, type_name=b"", extra=b""):
        head = field(1, name) + field(3, number) + field(4, 3 if many else 1) + field(5, kind)
        return field(2, head + (field(6, type_name) if type_name else b"") + extra)

    entry = field(1, b"StockEntry") + item(b"key", 1, 9) + item(b"value", 2, 3)
    old = field(8, field(3, 1))
    message = field(1, b"SampleDTO") + item(b"kind", 1, 14, type_name=b".SampleKind", extra=old)
    message += item(b"stock", 2, 11, many=True, type_name=b".SampleDTO.StockEntry")
    message += item(b"parts", 3, 11, many=True, type_name=b".SampleDTO")
    message += item(b"note", 4, 9, extra=b"\x48\x01" + field(17, 1))
    message += item(label, 5, 8, extra=b"\x48\x00")
    message += field(3, entry + field(7, field(7, 1)))
    message += field(8, field(1, b"side")) + field(8, field(1, b"_note"))
    message += field(9, field(1, 7) + field(2, 9)) + field(10, b"old")
    kinds = field(1, b"SampleKind") + field(2, field(1, b"SampleKind_NONE"))
    kinds += field(2, field(1, b"SampleKind_BIG") + field(2, 1))
    options = b"".join(field(key, b"x") for key in proto.OPTIONS)
    parts = field(1, b"sample.proto") + field(4, message) + field(5, kinds)
    return parts + field(8, options) + field(12, b"proto3")


def test_descriptor_becomes_proto_file_and_schema():
    text = base64.b64encode(descriptor()).decode()
    parts = [text[i : i + 60] for i in range(0, len(text), 60)]
    # Za ostatnim fragmentem w kodzie stoją nazwy właściwości.
    raw = proto.join([*parts, "Kind"])
    assert raw == descriptor()
    with pytest.raises(ProtocolError):
        proto.join(parts[:-1])
    source = proto.render(raw, "1.0")
    for line in (
        "enum SampleKind {\n  SampleKind_NONE = 0;\n  SampleKind_BIG = 1;\n}",
        '  reserved 7 to 8;\n  reserved "old";',
        "  SampleKind kind = 1 [deprecated = true];\n  map<string, int64> stock = 2;\n"
        "  repeated SampleDTO parts = 3;",
        "  optional string note = 4;\n  oneof side {\n    bool left = 5;\n  }",
    ):
        assert line in source
    data = proto.schema({"sample.proto": raw}, {}, "1.0")
    assert data["messages"]["SampleDTO"]["2"] == ["stock", "SampleDTO.StockEntry", "map"]
    code = extract.names(data, {"SampleDTO", "SampleKind", "Timestamp"})
    assert "class SampleKind(IntEnum):\n    NONE = 0\n    BIG = 1\n" in code
    assert "class Timestamp:\n    SECONDS = 1\n    NANOS = 2\n" in code
    with pytest.raises(ProtocolError, match="descriptor_missing_Brak"):
        extract.names(data, {"Brak"})
    # Nieznana część pliku oraz opcja pola, której zapis .proto by nie pokazał.
    packed = field(4, field(1, b"X") + field(2, field(1, b"n") + field(5, 5) + field(8, b"\x10\0")))
    for extra in (field(99, b"x"), packed):
        with pytest.raises(ProtocolError, match="descriptor_unknown"):
            proto.render(raw + extra, "1.0")


class FakeClient:
    """Klient z jednym plikiem .proto o podanej nazwie i jedną operacją."""

    types = range(2)

    def __init__(self, name=b"sample.proto", namespace=proto.MESSAGES, label=b"left"):
        raw = descriptor(label).replace(field(1, b"sample.proto"), field(1, name), 1)
        self.text = base64.b64encode(raw).decode()
        self.namespace, self.meta = namespace, self

    def type(self, index):
        name, space = (
            ("SampleReflection", self.namespace),
            ("RequestMapping", proto.NETWORK),
        )[index]
        return dict(name=name, namespace=space, methods=[index])

    def method(self, index):
        return dict(name=(".cctor", "Sample")[index], index=index, result=0, parameters=[])

    def type_name(self, index):
        return "NetworkRequest"

    def steps(self, method):
        if method["index"]:
            return [("text", "/game/sample"), ("const", 1)]
        return [("text", self.text[i : i + 60]) for i in range(0, len(self.text), 60)]


def test_extraction_writes_everything_or_nothing(tmp_path):
    docs, package = tmp_path / "docs", tmp_path / "bot/protocol"
    package.mkdir(parents=True)
    code = package.parent / "bot.py"
    code.write_text("from rocbot.protocol.names import Usuniety\n", encoding="utf-8")
    for client, reason in (
        (FakeClient(), "descriptor_missing_Usuniety"),
        (FakeClient(b"../../poza.proto"), "descriptor_name"),
        (FakeClient(namespace="Nowe"), "descriptor_unknown"),
        # Nazwa pola trafia do kodu w names.py.
        (FakeClient(label=b"x = 1\n    y"), "descriptor_name"),
    ):
        with pytest.raises(ProtocolError, match=reason):
            extract.write(client, "1.0", docs, package)
        assert not docs.exists() and not list(package.iterdir())
    code.write_text("from rocbot.protocol.names import SampleDTO\n", encoding="utf-8")
    data = extract.write(FakeClient(), "1.0", docs, package)
    assert data["endpoints"] == {"/game/sample": dict(method="POST", request=None, response=None)}
    assert {path.name for path in tmp_path.rglob("*") if path.is_file()} == {
        "bot.py",
        "endpoints.md",
        "names.py",
        "sample.proto",
        "schema-1.0.json",
    }


def test_interrupted_download_is_repeated(tmp_path, monkeypatch):
    calls = []

    def get(url, **options):
        calls.append(url)
        return SimpleNamespace(raise_for_status=lambda: None, content=b"abc")

    def interrupted(path, content):
        path.open("wb").close()
        raise OSError

    monkeypatch.setattr(extract.httpx, "get", get)
    urls = {"data": f"https://{extract.CDN}/Build/{'0' * 32}.data"}
    with monkeypatch.context() as patch, pytest.raises(OSError):
        patch.setattr(Path, "write_bytes", interrupted)
        extract.download(urls, tmp_path)
    for _ in range(2):
        assert extract.download(urls, tmp_path) == {"data": b"abc"}
    assert len(calls) == 2


def test_schema_changes_are_listed():
    before = dict(client="1", endpoints={}, enums={}, messages={"A": {"1": ["id", "int32"]}})
    after = dict(
        client="2",
        endpoints={"/game/b": {}},
        enums={},
        messages={"A": {"1": ["id", "int64"], "2": ["name", "string"]}},
    )
    assert list(extract.changes(before, after)) == ["+ Operacja /game/b", "~ Typ A: 1, 2"]


def test_client_addresses_come_from_recording(tmp_path):
    base = f"https://{extract.CDN}/Build/{'0' * 32}"
    entry = call("/game/startup", b"", b"")
    entry["request"]["headers"].append({"name": "X-ClientVersion", "value": "1.154.0"})
    entry["_initiator"] = dict(stack=dict(callFrames=[dict(url=base + ".wasm")]))
    data = dict(request=dict(url=base + ".data", headers=[]))
    version, found = extract.addresses(recording(tmp_path, entry, data))
    assert version == "1.154.0" and found == {"wasm": base + ".wasm", "data": base + ".data"}
    data["request"]["url"] = base.replace(extract.CDN, "example.org") + ".data"
    with pytest.raises(ProtocolError, match="client_files_missing"):
        extract.addresses(recording(tmp_path, entry, data))


@pytest.mark.parametrize(
    "name, expected",
    [
        ("errorType", "ERROR_TYPE"),
        ("definition_id", "DEFINITION_ID"),
        ("WorkerType_TRADING_VESSEL", "TRADING_VESSEL"),
        ("isRebuild", "IS_REBUILD"),
    ],
)
def test_constant_names(name, expected):
    assert extract.constant(name) == expected


def test_client_files():
    name, content = b"global-metadata.dat", b"abc"
    start = 20 + 12 + len(name)
    head = struct.pack("<I", start) + struct.pack("<3I", start, len(content), len(name)) + name
    packed = b"UnityWebData1.0\0" + head + content
    assert {key: bytes(value) for key, value in archive(packed).items()} == {name.decode(): content}
    with pytest.raises(ProtocolError, match="client_archive"):
        archive(b"UnityFS\0" + packed)

    def section(kind, *items):
        inner = bytes([len(items)]) + b"".join(items)
        return bytes([kind, len(inner)]) + inner

    # Jedna funkcja importowana i jedna własna: stałe 16 i -1, odczyt pamięci, wywołanie importu.
    code = b"\x00\x41\x10\x41\x7f\x28\x02\x04\x10\x00\x0b"
    module = Module(
        b"\0asm\1\0\0\0"
        + section(2, b"\x01a\x01b\x00\x00")
        + section(9, b"\x00\x41\x05\x0b\x01\x01")
        + section(10, bytes([len(code)]) + code)
        + section(11, b"\x00\x41\x08\x0b\x04\x2a\x00\x00\x00")
    )
    assert module.table == {5: 1} and module.word(8) == 42
    steps = [step for step in module.steps(1) if step[0] != "other"]
    assert steps == [("const", 16), ("const", 2**32 - 1), ("load", 4), ("call", 0)]
