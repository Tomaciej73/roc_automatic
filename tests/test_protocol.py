"""Dekoder nagrań, maskowanie i zgodność nazw pól ze schematem. Wszystkie dane są zmyślone."""

import base64
import json
import struct
from importlib.resources import files
from pathlib import Path

import pytest

from rocbot.protocol import extract, har, names, proto
from rocbot.protocol.client import Module, archive
from rocbot.protocol.protobuf import field
from rocbot.protocol.schema import Schema, schema
from rocbot.validation import ProtocolError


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


def test_decoder_names_fields_and_enums():
    worker = field(1, field(1, b"w-1")) + field(2, 1) + field(3, field(1, 4) + field(3, 7))
    worker += field(4, field(1, 1767175200) + field(2, 500_000_000))
    raw = field(1, 12) + field(2, field(1, field(1, b"w-0"))) + field(2, worker)
    assert schema().decode("WorkersPush", raw) == {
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


def test_decoder_reads_numbers_lists_and_maps():
    decode = schema().decode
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


def test_decoder_reports_fields_outside_schema():
    book = Schema(json.loads((files(extract.__package__) / "schema-1.153.0.json").read_text()))
    assert book.decode("UUID", field(1, b"x") + field(99, 5) + field(98, b"abc")) == {
        "value": "x",
        "?99": 5,
        "?98": "3 B",
    }
    assert book.envelope(wrap("NowyTypDTO", b"abc"))["content"] == [
        {"@type": "NowyTypDTO", "?": "3 B"}
    ]
    assert book.unknown.keys() == {"UUID.99", "UUID.98", "NowyTypDTO"}


def test_recording_shows_refusals_and_hides_people(tmp_path):
    player = field(1, 900100) + field(2, b"Nick")
    joined = wrap("ChatJoinedMessage", field(1, player))
    login = wrap("SocketLoginResponse", field(1, b"wss://x") + field(2, b"jwt"))
    # Numer gracza powtarza się w polu, którego nazwa o tym nie mówi.
    worker = wrap("WorkersPush", field(1, 900100))
    refused = field(names.WrappedResponse.ERROR_TYPE, 1344618096)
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
    first, refusal, repeated, failed = har.rows(path)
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
    assert repeated["response"][0]["city_id"] == "<ukryto-1>"
    assert failed["error"] == "decode_failed"
    open_names = har.rows(path, names=True)
    assert open_names[0]["response"][0]["player"] == {"id": 900100, "name": "Nick"}
    assert "jwt" not in json.dumps(open_names) and "tajny-token" not in json.dumps(open_names)
    assert "202 PRODUCTION_NO_FREE_PRODUCTION_SLOT" in har.line(refusal)


def test_json_answers_hide_account_data():
    text = json.dumps(
        dict(sessionId="s-1", accountId=900100, worldId=2, meta=dict(nickname="Nick", device="PC"))
    )
    assert har.body(text, har.Mask()) == dict(
        sessionId="<ukryto>",
        accountId="<ukryto-1>",
        worldId=2,
        meta=dict(nickname="<ukryto-2>", device="PC"),
    )
    assert har.body("to nie jest JSON", har.Mask()) == "16 zn."


def test_socket_frames(tmp_path):
    body = json.dumps(
        dict(type="SocketPush", serialized=wrap("WorkersPush", field(1, 200)).decode("latin1"))
    )
    head = "MESSAGE\nX-SocketServer-Plugin:{}\nX-SocketServer-Topic:alliance-900100\n"
    event = head.format("events") + "\n" + body + "\0"
    chat = head.format("chat") + "X-SocketServer-Method:send\r\n\r\n" + '{"message":"cześć"}\0'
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
    ]
    entry = call("/ws/stomp", b"", b"")
    entry |= dict(_webSocketMessages=frames)
    connect, push, talk, other = har.rows(recording(tmp_path, entry))
    assert (connect["time"], connect["command"]) == ("2025-12-31T10:00:00.250Z", "CONNECT")
    assert push["response"] == [{"@type": "WorkersPush", "city_id": 200}]
    assert (talk["plugin"], talk["method"], talk["topic"]) == ("chat", "send", "alliance")
    assert other["error"] == "decode_failed"
    text = json.dumps([connect, push, talk, other], ensure_ascii=False)
    assert not any(secret in text for secret in ("jwt", "cześć", "900100", "spoza"))
    assert "receive MESSAGE events → WorkersPush" in har.line(push)


def test_names_match_schema_and_code():
    """Po zmianie importów albo schematu uruchom python -m rocbot.protocol.extract."""
    package = Path(str(files("rocbot.protocol")))
    data = json.loads((package / "schema-1.153.0.json").read_text(encoding="utf-8"))
    expected = extract.names(data, extract.used(package.parent))
    assert (package / "names.py").read_text(encoding="utf-8") == expected


def test_shared_layouts_stay_equal():
    """Kod czyta te wiadomości wspólnie, więc numery i typy pól muszą pozostać zgodne."""
    messages = schema().messages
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


def descriptor():
    """Opis pliku .proto z listą wartości, mapą, listą, polem optional i grupą oneof."""

    def item(name, number, kind, *, many=False, type_name=b"", extra=b""):
        head = field(1, name) + field(3, number) + field(4, 3 if many else 1) + field(5, kind)
        return field(2, head + (field(6, type_name) if type_name else b"") + extra)

    entry = field(1, b"StockEntry") + item(b"key", 1, 9) + item(b"value", 2, 3)
    message = field(1, b"SampleDTO") + item(b"kind", 1, 14, type_name=b".SampleKind")
    message += item(b"stock", 2, 11, many=True, type_name=b".SampleDTO.StockEntry")
    message += item(b"parts", 3, 11, many=True, type_name=b".SampleDTO")
    message += item(b"note", 4, 9, extra=b"\x48\x01" + field(17, 1))
    message += item(b"left", 5, 8, extra=b"\x48\x00")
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
        "  SampleKind kind = 1;\n  map<string, int64> stock = 2;\n  repeated SampleDTO parts = 3;",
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
    with pytest.raises(ProtocolError, match="descriptor_unknown"):
        proto.render(raw + field(99, b"x"), "1.0")


def test_schema_changes_are_listed():
    before = Schema(
        dict(client="1", endpoints={}, enums={}, messages={"A": {"1": ["id", "int32"]}})
    )
    after = Schema(
        dict(
            client="2",
            endpoints={"/game/b": {}},
            enums={},
            messages={"A": {"1": ["id", "int64"], "2": ["name", "string"]}},
        )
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

    # Jedna funkcja importowana i jedna własna: stała 16, odczyt pamięci, wywołanie importu.
    code = b"\x00\x41\x10\x28\x02\x04\x10\x00\x0b"
    module = Module(
        b"\0asm\1\0\0\0"
        + section(2, b"\x01a\x01b\x00\x00")
        + section(9, b"\x00\x41\x05\x0b\x01\x01")
        + section(10, bytes([len(code)]) + code)
        + section(11, b"\x00\x41\x08\x0b\x04\x2a\x00\x00\x00")
    )
    assert module.table == {5: 1} and module.word(8) == 42
    steps = [step for step in module.steps(1) if step[0] != "other"]
    assert steps == [("const", 16), ("load", 4), ("call", 0)]
