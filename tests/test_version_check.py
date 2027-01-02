"""Porównanie formatu nowej wersji gry z tym, czego używa bot."""

import copy

import pytest

from rocbot.config import ROOT
from rocbot.protocol.check import client_files, differences, paths, spoken
from rocbot.protocol.schema import load
from rocbot.providers import compat


@pytest.fixture(scope="module")
def scope():
    old = load()
    return old, spoken(ROOT / "src" / "rocbot", old), paths()


def test_every_bot_request_is_compared(scope):
    old, types, endpoints = scope
    # Odczyt miasta bot bierze zwykle ze startup, a adres ma inną nazwę.
    assert {p for p in endpoints if p not in old["endpoints"]} <= {"/game/city"}
    assert {"BuildingDTO", "CityDTO", "WorkerDTO"} & types and len(types) > 40
    assert differences(old, copy.deepcopy(old), types, endpoints) == []


@pytest.mark.parametrize(
    "change, text",
    [
        (lambda s: s["messages"]["BuildingDTO"].pop("18"), "BuildingDTO: level"),
        (lambda s: s["messages"]["BuildingDTO"].update({"18": ["level", "string"]}), "level"),
        (lambda s: s["messages"].pop("BuildingDTO"), "BuildingDTO usunięty"),
        (lambda s: s["endpoints"].pop("/game/production/queue"), "queue usunięta"),
        (
            lambda s: s["messages"]["ProductionQueueRequest"].update({"99": ["sign", "string"]}),
            "ProductionQueueRequest: sign",
        ),
        # Zmiany, które botowi nie przeszkadzają.
        (lambda s: s["messages"]["BuildingDTO"].update({"99": ["new", "string"]}), None),
        (lambda s: s["messages"].update({"BrandNewDTO": {"1": ["id", "int64"]}}), None),
        (lambda s: s["endpoints"].pop("/game/alliance/city/incident/skip"), None),
    ],
)
def test_only_changes_that_matter_stop_orders(scope, change, text):
    old, types, endpoints = scope
    new = copy.deepcopy(old)
    change(new)
    found = differences(old, new, types, endpoints)
    assert (not found) if text is None else any(text in row for row in found)


def test_files_come_from_the_game_page():
    page = f'dataUrl: buildUrl + "/{"1" * 32}.data", codeUrl: buildUrl + "/{"2" * 32}.wasm",'
    assert client_files(page) == {"data": "1" * 32, "wasm": "2" * 32}
    assert client_files("inna strona") is None


async def test_result_is_kept_and_failure_is_retried_later(tmp_path, monkeypatch):
    monkeypatch.setenv("ROC_DATA_DIR", str(tmp_path))
    compat._FAILED.clear()
    answers, calls = [None, ["A"]], []

    async def measure(version, files):
        calls.append(version)
        return answers.pop(0)

    clock = [10000.0]
    monkeypatch.setattr(compat, "measure", measure)
    monkeypatch.setattr(compat.time, "monotonic", lambda: clock[0])
    files = {"data": "1" * 32, "wasm": "2" * 32}
    assert await compat.changes("2.0.0", files) is None
    assert await compat.changes("2.0.0", files) is None and len(calls) == 1
    clock[0] += compat.RETRY + 1
    # Drugie konto i restart korzystają z zapisanego wyniku.
    assert await compat.changes("2.0.0", files) == ["A"] == await compat.changes("2.0.0", files)
    assert len(calls) == 2 and not answers
    assert await compat.changes("2.0.0", None) is None and len(calls) == 2


async def test_broken_process_gives_no_result(monkeypatch):
    start = compat.asyncio.create_subprocess_exec
    files = {"data": "1" * 32, "wasm": "2" * 32}
    for code, result in (("raise SystemExit(1)", None), ("print('x')", None), ("print('[]')", [])):

        async def launch(program, *args, code=code, **kwargs):
            return await start(program, "-c", code, **kwargs)

        monkeypatch.setattr(compat.asyncio, "create_subprocess_exec", launch)
        assert await compat.measure("2.0.0", files) == result
