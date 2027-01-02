"""Syntetyczne odpowiedzi dla odbioru zapłaty, koszar oraz obsady incydentu."""

import asyncio
import base64
import json
from collections import Counter

import httpx
import pytest
from test_eu import wrap
from test_verified import client, wallet

from rocbot.accounts import Runner
from rocbot.catalog import latest, sample
from rocbot.config import read_config
from rocbot.har import check
from rocbot.har_events import Observations
from rocbot.models import Snapshot
from rocbot.providers import collections, production, wire
from rocbot.providers.wire import Fields
from rocbot.providers.wire import field as f
from rocbot.validation import ProtocolError


def test_separate_permissions(tmp_path):
    p = tmp_path / "ACC.ini"
    p.write_text(
        """[konto:test]
włączone=TAK
użytkownik=test
świat=2
klucz_hasła=demo
moduły=ALL
odbieraj_wojsko=TAK
odbieraj_sprzedaż=TAK
odbieraj_ulepszenia=TAK
""",
        encoding="utf-8",
    )
    _, accounts, errors = read_config(p)
    assert not errors
    (a,) = accounts
    assert a.collect_units and a.collect_sales and a.finish_upgrades
    assert not a.allow_gems and not a.allow_purchases


ORDER = f(1, b"00000000-0000-0000-0000-000000000001")
RECIPE = "Production2_Building_BronzeAge_Barracks_Infantry_1"
UNIT = collections.UNITS[RECIPE].encode()
LOCATION = f(1, f(1, b"unit"))
WORKER = f(1, f(1, b"person"))


def slot_packet(*, empty=False, status=2, extra=b""):
    item = f(1, b"iron_pendant") + f(2, 20)
    order = f(1, ORDER) + f(2, item) + f(3, f(1, 100)) + f(4, status) + f(5, f(1, b"buyer")) + extra
    return wrap(b"TradeOfferSlotsDTO", f(1, f(2, b"" if empty else order)) + f(2, 1))


def payment(tokens=310, order=ORDER):
    return (
        wrap(b"VoidResponse", b"")
        + wrap(b"QuestlinesDTO", b"")
        + wrap(b"WorkersPush", f(2, WORKER))
        + wrap(b"TradeOfferCollectedDTO", f(1, order))
        + wrap(b"InventoryUpdateDTO", wallet(tokens, b"trade_tokens"))
    )


def barracks(n=0, ready=True):
    data = f(1, LOCATION) + f(2, RECIPE.partition("_")[2].encode()) + f(18, 2) + f(11, 2)
    for i in range(n):
        data += f(
            6,
            f(1, 50 + i)
            + f(2, RECIPE.encode())
            + f(3, f(1, 100 + i * 120))
            + f(6, i)
            + f(7, int(ready))
            + f(14, 120),
        )
    return data


def squads(count=2):
    return b"".join(
        wrap(
            b"UnitSquadDTO", f(1, UNIT) + f(2, 12) + f(3, f(2, LOCATION) + f(3, i)) + f(5, 1000 + i)
        )
        for i in range(count)
    )


def army_reply(count=2):
    reward = f(1, b"type.googleapis.com/UnitRewardDTO") + f(2, f(2, UNIT) + f(3, 12))
    return (
        wrap(b"VoidResponse", b"")
        + wrap(b"BuildingDTO", barracks())
        + squads(count)
        + wrap(b"RewardsReceivedResponse", f(2, f(1, reward)) * 2 + f(3, b"collect_production"))
    )


def packet(tokens=10, n=0, ready=True, worker=WORKER):
    city = f(3, b"City_Capital") + f(4, barracks(n, ready)) + f(5, worker)
    goods = (
        wallet(tokens, b"trade_tokens") + wallet(50) + wallet(50, b"coins") + wallet(3, b"premium")
    )
    return wrap(b"CityDTO", city) + wrap(b"InventoryDTO", goods)


@pytest.fixture
def enabled(account, monkeypatch):
    async def skip(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", skip)
    return account.model_copy(
        update={
            "collect_sales": True,
            "collect_units": True,
            "army_priority": (),
            "modules": ("ArmyManager", "TradeManager"),
            "min_interval": 1,
        }
    )


@pytest.mark.parametrize("sale", [True, False])
async def test_payment_and_army_require_new_read(enabled, store, sale):
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            if sale:
                return httpx.Response(200, content=packet(tokens=310 if writes else 10))
            return httpx.Response(200, content=packet() + squads() if writes else packet(n=2))
        if req.url.path == "/game/trading/slots":
            return httpx.Response(200, content=slot_packet(empty=not sale or bool(writes)))
        request = Fields(req.content)
        if sale:
            assert req.url.path == "/game/trading/collect-accepted-offer"
            assert request.one(2) == ORDER and set(request.items) == {1, 2}
        else:
            assert req.url.path == "/game/production/collect-any-production"
            assert set(request.items) == {1, 2, 3} and request.one(1) == production.location("unit")
        writes.append(req.url.path)
        return httpx.Response(200, content=payment() if sale else army_reply())

    p = client(enabled, handler)
    runner = Runner(enabled, p, store)
    try:
        assert await runner.cycle()
        assert (
            len(writes) == 1
            and len(store.unsettled(runner.key)) == 1
            and not store.stats(runner.key)
        )
        assert await runner.cycle()
        assert not store.unsettled(runner.key) and len(writes) == 1
        assert store.stats(runner.key) == ({"trade_tokens": 300} if sale else {UNIT.decode(): 24})
        assert await runner.cycle() and len(writes) == 1
    finally:
        await p.close()


def test_no_implicit_actions_or_estimated_price(enabled, account):
    book = collections.slots(slot_packet())
    state, people = production.prepare(packet(n=2), None, enabled, 5000)
    assert not list(collections.offers(state, account, book, 5000))
    waiting, _ = production.prepare(packet(n=2, ready=False), None, enabled, 120)
    assert not list(
        collections.offers(waiting, enabled, collections.slots(slot_packet(status=1)), 120)
    )
    sale, units = collections.offers(state, enabled, book, 5000)
    assert sale.quantity == 20 and not sale.output
    for invalid in [
        payment(tokens=9),
        payment(order=f(1, b"other")),
        payment() + wrap(b"InventoryUpdateDTO", wallet(1, b"premium")),
    ]:
        with pytest.raises(ProtocolError):
            collections.evidence(invalid, sale, state, book, people)
    proof = collections.evidence(payment(), sale, state, book, people)
    fresh = Snapshot.model_validate(wire.startup(packet(tokens=310), enabled.city))
    assert not collections.verify(sale, proof, fresh, book)
    assert not collections.verify(sale, proof, fresh, None)
    with pytest.raises(ProtocolError):
        collections.evidence(army_reply(1), units, state, book)
    proof = collections.evidence(army_reply(), units, state, book)
    assert not collections.verify(units, proof, fresh, book)
    early, _ = production.prepare(packet(n=2, ready=False), None, enabled, 5000)
    assert not list(collections.offers(early, enabled, None, 5000))


def test_incident_workers_are_busy_then_released(enabled):
    busy = WORKER + f(3, f(1, 2) + f(3, 88))
    state, people = production.prepare(packet(worker=busy), None, enabled, 5000)
    assert state.workers == 0 and state.total_workers == state.incident_workers == 1
    assert not state.assignments and people["person"] == wire.INCIDENT
    report = Counter()
    obs = Observations(report)
    chest = f(1, b"ResourceRewardDTO") + f(2, f(2, b"research_points") + f(3, 1))
    for name, clock, row in (("solve", 100, busy), ("sync", 220, WORKER), ("collect", 231, None)):
        request = f(1, 88) + f(2, f(1, clock))
        if name == "solve":
            request += f(3, f(1, b"person"))
        if row:
            response = wrap(b"WorkersPush", f(2, row))
        else:
            response = (
                wrap(b"CityIncidentsDTO", f(1, b"City_Capital"))
                + wrap(b"RewardsReceivedResponse", f(2, f(1, chest)))
                + wrap(b"InventoryUpdateDTO", wallet(4, b"research_points"))
            )
        obs.observe(
            "incident/" + name,
            request,
            response,
            state.model_copy(update={"resources": {"research_points": 1}}),
        )
    # Saldo wzrosło z 1 do 4, ale skrzynia dała 1 punkt. Reszta odnowiła się sama.
    assert report["incydenty_punkty_badań"] == 1 and report["incydenty_odebrano"] == 1
    assert report["incydenty_do_synchronizacji_s"] == 120 and report["incydenty_zwolniono"] == 1


def test_battle_result_and_losses_are_declared_by_the_client():
    battle = f(2, f(1, b"battle"))
    steps = [
        ("start", battle),
        ("complete-wave", battle + f(3, f(1, 1)) + f(4, f(3, 2))),
        ("complete-wave", battle + f(3, f(1, 2)) + f(4, f(3, 3)) + f(4, f(3, 1))),
        ("validate", f(1, f(1, b"battle"))),
        ("finish", battle),
    ]
    report = Counter()
    obs = Observations(report)
    for recorded in (steps[1:], steps[:1] + steps[3:], steps):
        assert not report
        for name, request in recorded:
            obs.observe("battle/" + name, request, wrap(b"VoidResponse", b""), None)
    assert report == {"bitwy_przegrane": 1, "bitwy_straty": 6}


def upgraded():
    return f(1, LOCATION) + f(2, collections.UPGRADED.encode()) + f(18, 3) + f(11, 2)


def upgrading():
    return barracks() + f(
        10,
        f(1, 17)
        + f(2, ("Upgrade_" + collections.INFANTRY).encode())
        + f(3, 1)
        + f(4, f(1, 100))
        + f(6, f(1, 200)),
    )


def city_with_building(building, worker=WORKER):
    return wrap(b"CityDTO", f(3, b"City_Capital") + f(4, building) + f(5, worker)) + wrap(
        b"InventoryDTO", wallet(50) + wallet(50, b"coins") + wallet(3, b"premium")
    )


def test_finish_upgrade_only_after_end_and_release(enabled):
    a = enabled.model_copy(update={"finish_upgrades": True})
    busy = WORKER + f(3, f(2, f(1, b"unit")))
    occupied, _ = production.prepare(city_with_building(upgrading(), busy), None, a, 210)
    assert not list(collections.offers(occupied, a, None, 210))
    state, people = production.prepare(city_with_building(upgrading()), None, a, 210)
    assert 200 in state.deadlines
    assert not list(collections.offers(state, a, None, 199))
    assert not list(collections.offers(state, enabled, None, 210))
    (offer,) = collections.offers(state, a, None, 210)
    assert collections.body(offer, f(1, 210), None) == f(1, LOCATION) + f(2, f(1, 210))
    raw = wrap(b"BuildingDTO", upgraded()) + wrap(b"WorkersPush", f(2, WORKER))
    raw += wrap(b"PoolTaskDTO", b"")
    # Koszary z logu: w odpowiedzi są jeszcze dwa stacjonujące oddziały.
    raw += wrap(b"UnitSquadDTO", b"") * 2
    proof = collections.evidence(raw, offer, state, None, people)
    assert not collections.verify(offer, proof, state, None)
    assert not collections.verify(offer, proof, occupied, None)
    for bad in [
        raw + wrap(b"InventoryUpdateDTO", wallet(2, b"premium")),
        wrap(b"BuildingDTO", upgrading()) + wrap(b"WorkersPush", f(2, WORKER)),
    ]:
        with pytest.raises(ProtocolError):
            collections.evidence(bad, offer, state, None, people)
    fresh, _ = production.prepare(city_with_building(upgraded()), None, a, 220)
    assert collections.verify(offer, proof, fresh, None).outcome == "confirmed"


async def test_finish_only_does_not_start_construction(enabled, store):
    a = enabled.model_copy(
        update={
            "modules": ("ConstructionManager",),
            "construction_priority": (),
            "finish_upgrades": True,
        }
    )
    writes = []

    def handle(req):
        if req.url.path == "/game/startup":
            return httpx.Response(
                200, content=city_with_building(upgraded() if writes else upgrading())
            )
        assert req.url.path == "/game/building/finish-upgrade"
        writes.append(req.url.path)
        return httpx.Response(
            200, content=wrap(b"BuildingDTO", upgraded()) + wrap(b"WorkersPush", f(2, WORKER))
        )

    p = client(a, handle)
    runner = Runner(a, p, store)
    try:
        assert await runner.cycle()
        assert store.unsettled(runner.key)
        assert await runner.cycle()
        assert not store.unsettled(runner.key) and len(writes) == 1
        assert store.stored(runner.key).buildings[0].level == 3
    finally:
        await p.close()


def test_catalog_is_bounded_and_excludes_unknown_values(tmp_path):
    row = f(1, collections.INFANTRY.encode()) + f(3, 4) + f(4, 5)
    row += f(
        5, f(1, b"type.googleapis.com/ProductionComponentDTO") + f(2, f(1, b"food") + f(2, 450))
    )
    row += f(18, 2**64 - 2700)
    row += f(20, b"private@example.invalid") + f(21, 1798642481)
    entry = Fields(wrap(b"BuildingDefinitionDTO", row)).one(1)
    unused = Fields(wrap(b"PlayerDTO", f(1, b"PRIVATE"))).one(1)
    report = sample(wrap(b"GameDesignResponse", f(2, entry) + f(2, unused)))
    assert len(report["definitions"]) == 1
    log = tmp_path / "roc.jsonl"
    log.write_text(
        json.dumps(
            {
                "account": "PRIVATE",
                "module": "validation",
                "operation": "gamedesign",
                "result": "BuildingDefinitionDTO",
                "details": {"catalog": report},
            }
        )
        + "\n{",
        encoding="utf-8",
    )
    text = json.dumps(latest(log))
    assert "ProductionComponentDTO" in text and "food" in text and "450" in text
    assert "-2700" in text
    assert all(v not in text for v in ("PRIVATE", "private@example", "1798642481", "PlayerDTO"))


def test_training_har_does_not_require_a_resource_name(tmp_path):
    def entry(op, req, raw):
        return {
            "request": {
                "url": "https://eu2.riseofcultures.com/game/" + op,
                "method": "POST",
                "headers": [],
                "postData": {"text": req.decode("latin1")},
            },
            "response": {
                "status": 200,
                "content": {
                    "mimeType": "application/x-protobuf",
                    "encoding": "base64",
                    "text": base64.b64encode(raw).decode(),
                },
            },
        }

    ts = f(1, 1000)
    slot = (
        f(1, production.location("unit"))
        + f(2, RECIPE.encode())
        + f(3, ts)
        + f(4, WORKER)
        + f(5, b"")
    )
    request = f(1, ts) + f(2, slot) * 2
    start = wrap(b"BuildingDTO", barracks(2)) + wrap(
        b"InventoryUpdateDTO", wallet(40) + wallet(30, b"coins")
    )
    collect = f(1, production.location("unit")) + f(2, ts) + f(3, 1)
    entries = [
        entry("startup", b"", packet()),
        entry("production/queue", request, start),
        entry("production/collect-any-production", collect, army_reply()),
    ]
    har = tmp_path / "sample.har"
    har.write_text(json.dumps({"log": {"entries": entries}}), encoding="utf-8")
    report = check(har)
    assert report["odbiory_wojska"] == 1 and report["odebrano_piechota_brąz"] == 24
    assert report["piechota_brąz_koszt_coins"] == 20 and report["piechota_brąz_zlecenia"] == 2


def test_alliance_only_sale_is_collectable():
    public, private = (collections.slots(slot_packet(extra=x)) for x in (b"", f(6, 1)))
    assert private.sales == public.sales and len(private.sales) == 1
    # Oferta bez kupującego i pole spoza schematu nie dają zlecenia odbioru.
    for raw in (slot_packet(status=1, extra=f(6, 1)), slot_packet(extra=f(7, 1))):
        assert not collections.slots(raw).sales


def test_trade_har_requires_matching_listing_and_sale():
    state = Snapshot.model_validate(wire.startup(packet(), "City_Capital"))
    report = Counter()
    obs = Observations(report)
    obs.observe("trading/slots", b"", slot_packet(), state)
    obs.observe("trading/collect-accepted-offer", f(2, ORDER), payment(), state)
    assert report["sprzedaż_żetony"] == 300 and report["sprzedano_iron_pendant"] == 20
    global_entry = f(1, ORDER) + f(2, f(1, b"marble_bust") + f(2, 100))
    offers = wrap(b"GlobalTradeOffersDTO", f(1, f(2, global_entry)))
    obs.observe("trading/global-offers", b"", offers, state)
    after = wrap(b"TradeOfferAcceptedDTO", f(1, ORDER)) + wrap(
        b"InventoryUpdateDTO", wallet(200, b"marble_bust") + wallet(500, b"trade_tokens")
    )
    state = state.model_copy(update={"resources": {"marble_bust": 100, "trade_tokens": 2000}})
    obs.observe("trading/accept-offer", f(2, b"wrong"), after, state)
    assert not report["zakupy_globalne"]
    obs.observe("trading/accept-offer", f(2, ORDER), after, state)
    assert report["zakup_żetony"] == 1500 and report["kupiono_marble_bust"] == 100
