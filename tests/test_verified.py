"""Syntetyczne odpowiedzi w kształcie obserwowanym w wersji 1.153.0."""

import asyncio
import time
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr
from test_eu import design, portal, wrap

from rocbot import pl
from rocbot.accounts import Runner
from rocbot.logging.messages import describe
from rocbot.models import Offer, Receipt, Snapshot
from rocbot.protocol.names import SoftErrorType
from rocbot.providers import compat
from rocbot.providers.eu import GAME, ReadOnly, Verified, create_provider
from rocbot.providers.production import VERSION, body, evidence, overspent, prepare, verify
from rocbot.providers.wire import Fields, inventory, startup
from rocbot.providers.wire import field as f
from rocbot.storage import Store, identity
from rocbot.validation import Pause, ProtocolError


def wallet(amount, asset=b"food"):
    definition = f(1, b"type.googleapis.com/ResourceDefinitionDTO") + f(2, f(1, asset))
    return f(1, f(1, definition) + (f(2, amount) if amount else b""))


def farm(now, jobs):
    raw = f(1, f(1, f(1, b"unit"))) + f(2, b"Building_BronzeAge_Farm_Rural_3") + f(11, 3) + f(18, 6)
    for position, serial in enumerate(jobs):
        start = {1: now - 3700, 2: now - 100}.get(serial, 0)
        row = (
            f(1, serial)
            + f(2, b"Production4_Building_BronzeAge_Farm_Rural_3")
            + f(3, f(1, start))
            + f(6, position)
            + f(7, int(serial == 1))
            + f(14, 3600)
        )
        raw += f(6, row)
    return raw


def packet(now, jobs=(1, 2, 3), amount=2):
    raw = f(3, b"City_Capital") + f(4, farm(now, jobs))
    for n in range(4):
        raw += f(
            5, f(1, f(1, f"worker{n}".encode())) + (f(3, f(2, f(1, b"unit"))) if n < 3 else b"")
        )
    return wrap(b"CityDTO", raw) + wrap(
        b"InventoryDTO", wallet(amount) + wallet(10, b"coins") + wallet(1, b"premium")
    )


def response(now, jobs, amount=None):
    raw = wrap(b"VoidResponse", b"") + wrap(b"BuildingDTO", farm(now, jobs))
    return raw + (wrap(b"InventoryUpdateDTO", wallet(amount)) if amount else b"")


@pytest.fixture
def live(account, monkeypatch):
    async def no_wait(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", no_wait)
    return account.model_copy(
        update={"modules": ("ResourceCollector", "ProductionManager"), "min_interval": 1}
    )


def client(a, handler, kind=Verified, *, handle_all=False):
    def dispatch(req):
        if not handle_all:
            if req.url.path == "/game/gamedesign" and "CityOptimizer" not in a.modules:
                return httpx.Response(200, content=design())
            if req.url.path == "/game/trading/slots" and "TradeManager" not in a.modules:
                return httpx.Response(200, content=wrap(b"TradeOfferSlotsDTO", b"\x10\x00"))
        if req.url.path.startswith("/game/"):
            return handler(req)
        if str(req.url) == GAME + "/":
            return httpx.Response(200, text=f'clientVersion="{VERSION}"')
        return portal(req)

    return kind(a, SecretStr("local"), httpx.MockTransport(dispatch))


async def test_two_phase_and_restart(live, tmp_path):
    now = int(time.time())
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            state = [packet(now), packet(now, (2, 3), 12), packet(now, (2, 3, 4), 12)][len(writes)]
            return httpx.Response(200, content=state)
        request = Fields(req.content)
        writes.append(req.url.path)
        if len(writes) == 1:
            assert req.url.path == "/game/production/collect-any-production"
            assert request.text(4) == "food" and request.number(3) == 1
            return httpx.Response(200, content=response(now, (2, 3), 12))
        assert req.url.path == "/game/production/queue"
        row = Fields(request.one(2))
        assert row.text(2).startswith("Production4_") and len(list(row.many(4))) == 3
        return httpx.Response(200, content=response(now, (2, 3, 4)))

    key = identity(live)
    path = tmp_path / "restart.sqlite"
    for stage in range(3):
        store = Store(path)
        store.restore(live)
        provider = client(live, handler)
        due = await Runner(live, provider, store).cycle()
        await provider.close()
        assert due is not None
        assert store.stats(key) == ({"food": 10} if stage else {})
        assert store.period(key, 3600) == store.stats(key)
        assert len(store.unsettled(key)) == int(stage < 2)
        assert len(writes) == min(stage + 1, 2)
        if stage == 2:
            assert 0 < due - time.time() <= live.sync_interval
            assert (
                store.db.execute(
                    "SELECT COUNT(*) FROM history WHERE result='confirmed'"
                ).fetchone()[0]
                == 2
            )
        else:
            assert due < time.time() + 5
        store.close()


@pytest.mark.parametrize("mode", ["simulate", "observe"])
async def test_no_write_in_passive_mode(mode, live, store):
    a = live.model_copy(update={"mode": mode})
    paths = []

    def handler(req):
        paths.append(req.url.path)
        return httpx.Response(200, content=packet(int(time.time())))

    provider = client(a, handler)
    assert await Runner(a, provider, store).cycle()
    with pytest.raises(Pause):
        await provider.execute(provider.current.offers[0])
    assert paths == ["/game/startup"]
    assert not store.db.execute("SELECT 1 FROM intents").fetchone()
    await provider.close()


async def test_unknown_version_and_empty_queue(live):
    p = create_provider(live, SecretStr("local"))
    p.version = "changed"
    # Bez wyniku sprawdzenia nowej wersji miasto jest tylko czytane.
    state = p.parse(packet(5000))
    assert state.production and not state.offers
    with pytest.raises(Pause):
        await p.execute(prepare(packet(5000), None, live, 5000)[0].offers[0])
    await p.close()
    state = Snapshot.model_validate(startup(packet(5000, ()), live.city))
    assert state.production == [] and state.assignments == {"unit": 3}
    assert inventory(wallet(0)) == {"food": 0}
    assert inventory(
        f(1, f(1, f(1, b"ResourceDefinitionDTO") + f(2, f(1, b"coins"))) + b"\x10\x00")
    ) == {"coins": 0}
    with pytest.raises(ProtocolError):
        inventory(wallet(1) + wallet(2))


def test_queue_details_and_confirmation(live):
    state, people = prepare(packet(5000), None, live, 5000)
    assert len(state.production) == 3 and state.production[2].start is None
    assert (state.workers, state.total_workers) == (1, 4)
    assert state.production[0].ready and state.production[1].end == 8500
    offer = state.offers[0]
    ts = f(1, 5000)
    proof = evidence(response(5000, (2, 3), 12), offer, state, ts)
    assert verify(offer, proof, state) is None
    new, people = prepare(packet(5000, (2, 3), 12), None, live, 5000)
    assert verify(offer, proof, new).gained == {"food": 10}
    with pytest.raises(ProtocolError):
        body(new.offers[0], {}, ts)
    assert len(list(Fields(Fields(body(new.offers[0], people, ts)).one(2)).many(4))) == 3
    for bad in [
        response(5000, (2, 3)),
        response(5000, (2, 3), 2),
        response(5000, (1, 2, 3), 12),
        response(5000, (2, 3), 12) + wrap(b"InventoryUpdateDTO", wallet(1, b"premium")),
    ]:
        with pytest.raises(ProtocolError):
            evidence(bad, offer, state, ts)


EXPIRED = SoftErrorType.REQUEST_SESSION_EXPIRED


def reply(answer):
    if isinstance(answer, Exception):
        raise answer
    status, content = answer
    return httpx.Response(status, content=content)


def pass_time(store, seconds):
    """Cofnij zapisane zamiary, jakby od wysłania minęło więcej czasu."""
    with store.db:
        store.db.execute("UPDATE history SET at=at-? WHERE result='pending'", (seconds,))


def capture(monkeypatch, wanted):
    """Zdarzenia dostawcy o podanym wyniku, w postaci zapisywanej w dzienniku."""
    seen = []

    def event(_, module, operation, result, **details):
        details.pop("level", None)
        if result == wanted:
            seen.append(dict(module=module, operation=operation, result=result, details=details))

    monkeypatch.setattr("rocbot.providers.eu.event", event)
    return seen


def results(store, operation="collect"):
    rows = store.db.execute(
        "SELECT result FROM history WHERE operation=? ORDER BY rowid", (operation,)
    )
    return [row[0] for row in rows]


@pytest.mark.parametrize("executed", [False, True])
@pytest.mark.parametrize(
    "answer",
    [
        httpx.ReadTimeout("no response"),
        httpx.RemoteProtocolError("disconnected"),
        (500, b""),
        (202, b""),
    ],
)
async def test_lost_reply_is_settled_by_state_and_never_resent(live, store, answer, executed):
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",)})
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            done = executed and writes
            return httpx.Response(200, content=packet(now, (2, 3), 12) if done else packet(now))
        writes.append(1)
        return reply(answer)

    provider = client(a, handler)
    runner = Runner(a, provider, store)
    assert await runner.cycle() and store.failures(runner.key) == 1
    # Do upływu czasu na odpowiedź są tylko odczyty. Czekanie nie jest awarią.
    pass_time(store, 250)
    for _ in range(2):
        assert 40 < await runner.cycle() - time.time() <= 51
        assert store.unsettled(runner.key) and store.failures(runner.key) == 0
    pass_time(store, 60)
    assert await runner.cycle() and not store.unsettled(runner.key)
    assert results(store) == ["pending", "unknown" if executed else "rejected"]
    # W tym samym stanie miasta zlecenie nie wychodzi ponownie. Zysku bez dowodu nie ma.
    assert await runner.cycle()
    assert writes == [1] and not store.stats(runner.key)
    await provider.close()


async def test_unexplained_refusal_does_not_hold_the_account(live, store):
    """Odmowa bez przyczyny: wynik daje najbliższy odczyt, a to zlecenie czeka kilka godzin."""
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",)})
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            # Zmienne saldo daje nowy klucz zlecenia, mimo to nie wychodzi ono ponownie.
            return httpx.Response(200, content=packet(now, amount=2 + len(writes)))
        writes.append(1)
        return reply((202, f(5, SoftErrorType.GENERAL_UNKNOWN)))

    provider = client(a, handler)
    runner = Runner(a, provider, store)
    assert await runner.cycle() - time.time() < 5 and store.failures(runner.key) == 0
    for _ in range(3):
        assert await runner.cycle() and not store.unsettled(runner.key)
    assert writes == [1] and not provider.needs_login
    await provider.close()


async def test_time_for_reply_counts_from_last_sending(live, store):
    a = live.model_copy(update={"modules": ("ResourceCollector",)})
    now = int(time.time())
    answers = [httpx.ConnectError("no route"), httpx.ReadTimeout("no response")]

    def handler(req):
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=packet(now))
        return reply(answers.pop(0))

    provider = client(a, handler)
    runner = Runner(a, provider, store)
    assert await runner.cycle() and not store.unsettled(runner.key)
    pass_time(store, 3600)
    # Drugie wysłanie dopiero gubi odpowiedź, więc czas liczy się od niego.
    for _ in range(2):
        assert await runner.cycle() and store.unsettled(runner.key)
    assert not answers and results(store) == ["pending", "released", "pending"]
    await provider.close()


async def test_state_read_too_early_does_not_settle_write(live, store, monkeypatch):
    """Odczyt zaczął się przed upływem czasu na odpowiedź, a skończył po nim."""
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",)})

    clock, delay = time.time, 0

    def handler(req):
        nonlocal delay
        if req.url.path == "/game/startup":
            delay = 20
            return httpx.Response(200, content=packet(now))
        return httpx.Response(500)

    provider = client(a, handler)
    runner = Runner(a, provider, store)
    assert await runner.cycle()
    pass_time(store, 290)
    delay = 0
    with monkeypatch.context() as patch:
        patch.setattr(time, "time", lambda: clock() + delay)
        patch.setattr("rocbot.tasks.time", lambda: clock() + delay)
        due = await runner.cycle()
    # Ten odczyt niczego nie rozstrzygnął, więc następny wypada od razu, a nie w zwykłym rytmie.
    assert store.unsettled(runner.key) and 20 < due - time.time() < 25
    pass_time(store, 20)
    assert await runner.cycle() and not store.unsettled(runner.key)
    await provider.close()


@pytest.mark.parametrize(
    "answer, counts",
    [
        (lambda now: response(now, (2, 3), 12) + wrap(b"IncidentDTO", b""), {"IncidentDTO": 1}),
        (lambda now: response(now, (2, 3), 12) + wrap(b"Nieznana", b""), {"other": 1}),
        # Następny wpis skończył się, zanim żądanie dotarło na serwer.
        (lambda now: response(now, (3,), 22), {"BuildingDTO": 1, "InventoryUpdateDTO": 1}),
        # Razem z odbiorem przyszła inna nagroda.
        (
            lambda now: (
                response(now, (2, 3))
                + wrap(b"InventoryUpdateDTO", wallet(12) + wallet(11, b"coins"))
            ),
            {"InventoryUpdateDTO": 1},
        ),
        (lambda now: b"\x0a\xff", {"undecodable": 1}),
    ],
    ids=["dodatkowa", "spoza_schematu", "kolejny_wpis", "nagroda", "nieczytelna"],
)
async def test_unmatched_reply_is_settled_by_state(live, store, monkeypatch, answer, counts):
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",)})
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=packet(now, (2, 3), 12) if writes else packet(now))
        writes.append(1)
        return httpx.Response(200, content=answer(now))

    seen = capture(monkeypatch, "check_state")
    provider = client(a, handler)
    runner = Runner(a, provider, store)
    assert await runner.cycle() and store.unsettled(runner.key)
    (row,) = seen
    assert row["module"] == "ResourceCollector" and row["operation"] == "collect"
    assert counts.items() <= row["details"]["reply_counts"].items()
    text = describe(row, None)
    assert "odpowiedź nie potwierdza wyniku. Rozstrzygnie to stan miasta" in text
    assert all(f"{name}={count}" in text for name, count in counts.items())
    pass_time(store, 310)
    assert await runner.cycle() and not store.unsettled(runner.key)
    assert results(store) == ["pending", "unknown"]
    assert await runner.cycle() and not store.failures(runner.key)
    assert writes == [1] and not store.stats(runner.key)
    await provider.close()


async def test_unexpected_cost_stops_account(live, store, monkeypatch):
    """Odbiór jest darmowy. Jeśli ubyło po nim monet, dalsze zapisy czekają na właściciela."""
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",)})
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=packet(now, (2, 3), 12) if writes else packet(now))
        writes.append(1)
        paid = wrap(b"InventoryUpdateDTO", wallet(12) + wallet(9, b"coins"))
        return httpx.Response(200, content=response(now, (2, 3)) + paid)

    seen = capture(monkeypatch, "overspent")
    provider = client(a, handler)
    runner = Runner(a, provider, store)
    assert await runner.cycle() is None
    assert store.restore(a) == (None, "overspent") and store.unsettled(runner.key)
    assert "koszt zlecenia" in pl.reason("overspent")
    # Log podaje zasób i różnicę, bo sprawę musi wyjaśnić człowiek.
    (row,) = seen
    assert row["details"]["missing"] == {"coins": 1}
    assert "Różnica coins=1 · VoidResponse=1" in describe(row, None)
    # Po ręcznym wznowieniu decyduje stan miasta.
    resumed = a.model_copy(update={"resume_generation": 1})
    assert store.restore(resumed)[0]
    pass_time(store, 310)
    assert await Runner(resumed, provider, store).cycle() and not store.unsettled(runner.key)
    assert results(store) == ["pending", "unknown"] and writes == [1]
    await provider.close()


@pytest.mark.parametrize(
    "balances, expected",
    [
        ({"coins": 60, "food": 40}, {}),
        ({"coins": 80}, {}),
        ({"coins": 59, "food": 40}, {"coins": 1}),
        ({"food": 30}, {"food": 10}),
        ({"premium": 4}, {"premium": 1}),
        ({"iron_pendant": 1}, {}),
    ],
)
def test_overspending_is_measured_against_order_cost(balances, expected):
    state = SimpleNamespace(resources={"coins": 100, "food": 50, "premium": 5})
    order = SimpleNamespace(cost={"coins": 40, "food": 10})
    rows = b"".join(wallet(amount, name.encode()) for name, amount in balances.items())
    raw = wrap(b"WorkersPush", f(1, 200)) + wrap(b"InventoryUpdateDTO", rows)
    assert overspent(raw, order, state) == expected
    # Liczy się ostatnie saldo. Nieczytelna odpowiedź niczego nie dowodzi.
    full = wrap(b"InventoryUpdateDTO", b"".join(wallet(100, k.encode()) for k in balances))
    assert not overspent(raw + full, order, state) and not overspent(raw[:-1], order, state)


async def test_accepted_write_without_matching_state_does_not_block(live, store):
    """Gracz wydał żywność przed kolejnym odczytem, więc przyrostu nie da się potwierdzić."""
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",)})
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=packet(now, (2, 3), 7) if writes else packet(now))
        writes.append(1)
        return httpx.Response(200, content=response(now, (2, 3), 12))

    provider = client(a, handler)
    runner = Runner(a, provider, store)
    for _ in range(3):
        assert await runner.cycle()
        assert store.unsettled(runner.key) and store.failures(runner.key) == 0
    pass_time(store, 310)
    assert await runner.cycle() and not store.unsettled(runner.key)
    assert results(store) == ["pending", "awaiting_sync", "unknown"]
    assert writes == [1] and not store.stats(runner.key)
    await provider.close()


@pytest.mark.parametrize(
    "status,code,reason",
    [
        (401, 0, "session_expired"),
        (417, 0, "session_expired"),
        (202, EXPIRED, "session_taken"),
        # Klient gry nie sprawdza statusu, wystarcza mu errorType.
        (200, EXPIRED, "session_taken"),
        (202, SoftErrorType.REQUEST_CLIENT_OUT_OF_DATE, "new_version"),
    ],
)
async def test_relogin_or_conflict(live, store, status, code, reason):
    counter = []

    def handler(req):
        counter.append(1)
        if len(counter) == 1:
            return httpx.Response(status, content=f(5, code))
        return httpx.Response(200, content=packet(5000, ()))

    provider = client(live, handler, ReadOnly)
    runner = Runner(live, provider, store)
    due = await runner.cycle()
    assert provider.needs_login
    assert due >= time.time() + live.renewal_delay - 2
    assert store.failures(runner.key) == 0
    assert store.db.execute("SELECT reason FROM accounts").fetchone()[0] == reason
    assert store.restore(live)[0] == pytest.approx(due, abs=0.1)
    assert await runner.cycle() and not provider.needs_login
    assert store.stored(runner.key).workers == 1
    await provider.close()


def refusing(live, answer):
    """Pierwszy zapis dostaje odmowę. Następny odbiera żywność i zmienia stan miasta."""
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",)})
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            state = packet(now, (2, 3), 12) if len(writes) > 1 else packet(now)
            return httpx.Response(200, content=state)
        writes.append(req.headers["x-request-id"])
        if len(writes) == 1:
            return reply(answer)
        return httpx.Response(200, content=response(now, (2, 3), 12))

    return a, client(a, handler), writes


@pytest.mark.parametrize(
    "answer,reason",
    [
        ((401, b""), "session_expired"),
        ((417, b""), "session_expired"),
        ((202, f(5, EXPIRED)), "session_taken"),
        ((202, f(5, SoftErrorType.REQUEST_CONCURRENCY_TIMEOUT)), "temporary"),
        ((429, b""), "temporary"),
        # Bez połączenia żądanie w ogóle nie wyszło.
        (httpx.ConnectError("no route"), "temporary"),
        (httpx.ConnectTimeout("no route"), "temporary"),
    ],
)
async def test_refused_write_is_planned_again(live, store, answer, reason):
    a, provider, writes = refusing(live, answer)
    runner = Runner(a, provider, store)
    lost = reason != "temporary"
    due = await runner.cycle()
    assert due >= time.time() + (a.renewal_delay if lost else 59) - 2
    assert store.db.execute("SELECT reason FROM accounts").fetchone()[0] == reason
    assert provider.needs_login is lost and not store.unsettled(runner.key)
    # Po nowym odczycie to samo zlecenie wychodzi raz jeszcze i zostaje rozliczone raz.
    assert await runner.cycle() and await runner.cycle()
    assert len(set(writes)) == 2 and store.stats(runner.key) == {"food": 10}
    assert not store.unsettled(runner.key)
    await provider.close()


async def test_write_refused_with_every_session_is_given_up(live, store):
    """Serwer przyjmuje logowanie i odczyt, ale stale odrzuca zapis razem z sesją."""
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",), "login_limit": 9})
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=packet(now))
        writes.append(1)
        return httpx.Response(401)

    provider = client(a, handler)
    runner = Runner(a, provider, store)
    for _ in range(5):
        assert await runner.cycle()
    assert results(store) == ["pending", "session_refused"] * 2 + ["pending", "rejected"]
    assert len(writes) == 3 and not provider.needs_login and not store.failures(runner.key)
    await provider.close()


def test_session_refusals_count_since_last_result(account, store, offer):
    order = Offer.model_validate(offer)
    key = store.key_for(account)

    def refuse(result):
        assert store.reserve(key, order)
        store.release(key, order, result)
        return store.session_refusals(key)

    assert [refuse("session_refused"), refuse("released"), refuse("session_refused")] == [1, 1, 2]
    other = account.model_copy(update={"username": "Inny"})
    store.restore(other)
    assert store.session_refusals(store.key_for(other)) == 0
    assert store.reserve(key, order)
    done = Receipt(operation="produce", request_id=order.request_id, outcome="confirmed", end=5)
    store.confirm(key, order, done)
    assert store.session_refusals(key) == 0


async def test_outdated_order_is_dropped(live, store):
    full = f(5, SoftErrorType.PRODUCTION_NO_FREE_PRODUCTION_SLOT)
    a, provider, writes = refusing(live, (202, full))
    runner = Runner(a, provider, store)
    # Przy niezmienionym stanie odrzucone zlecenie nie jest wysyłane drugi raz.
    assert await runner.cycle() and await runner.cycle()
    assert len(writes) == 1 and not store.unsettled(runner.key)
    assert store.db.execute("SELECT reason FROM errors").fetchall()[0][0] == "collect_rejected"
    assert store.failures(runner.key) == 0 and not provider.needs_login
    await provider.close()


@pytest.mark.parametrize(
    "answer",
    [(202, f(5, SoftErrorType.VOUCHER_NOT_FOUND)), (202, f(5, 123)), (400, b""), (404, b"")],
)
async def test_unexplained_refusal_skips_only_that_order(live, store, answer):
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",)})
    writes = []

    def handler(req):
        if req.url.path == "/game/startup":
            # Saldo zmienia się co odczyt, więc klucz zlecenia nie chroni przed powtórką.
            return httpx.Response(200, content=packet(now, amount=2 + len(writes)))
        writes.append(1)
        return reply(answer)

    provider = client(a, handler)
    runner = Runner(a, provider, store)
    for _ in range(4):
        assert await runner.cycle()
    assert writes == [1] and not store.unsettled(runner.key) and not store.failures(runner.key)
    (order,) = [o for o in provider.parse(packet(now)).offers if o.operation == "collect"]
    assert store.refused_before(runner.key, order, 3600)
    with store.db:
        store.db.execute("UPDATE history SET at=at-30000 WHERE result='declined'")
    assert not store.refused_before(runner.key, order, 6 * 3600)
    # Seria odmów oznacza zmianę po stronie gry, więc konto czeka na właściciela.
    for _ in range(9):
        count = store.declined(runner.key, order)
    assert count == 10
    await provider.close()


async def test_refusal_without_code_is_settled_by_state(live, store):
    a, provider, writes = refusing(live, (202, b""))
    runner = Runner(a, provider, store)
    assert await runner.cycle() and store.unsettled(runner.key)
    pass_time(store, 400)
    assert await runner.cycle() and not store.unsettled(runner.key)
    assert len(writes) == 1
    await provider.close()


@pytest.mark.parametrize(
    "code, lost", [(SoftErrorType.PRODUCTION_NO_FREE_PRODUCTION_SLOT, False), (EXPIRED, True)]
)
async def test_refusal_with_status_200_is_not_a_reply(live, store, code, lost):
    """Klient gry nie sprawdza statusu, wystarcza mu errorType."""
    now = int(time.time())
    a = live.model_copy(update={"modules": ("ResourceCollector",)})

    def handler(req):
        raw = packet(now) if req.url.path == "/game/startup" else f(5, code)
        return httpx.Response(200, content=raw)

    provider = client(a, handler)
    runner = Runner(a, provider, store)
    assert await runner.cycle() and not store.unsettled(runner.key)
    assert provider.needs_login is lost
    await provider.close()


@pytest.mark.parametrize("code", [0, SoftErrorType.GENERAL_UNKNOWN, 1890651362, 123])
async def test_refused_catalog_and_market_do_not_stop_account(live, store, code):
    a = live.model_copy(update={"modules": ("CityOptimizer", "TradeManager")})
    seen = []

    def handler(req):
        seen.append(req.url.path)
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=packet(5000, ()))
        return httpx.Response(202, content=f(5, code))

    provider = client(a, handler)
    assert await Runner(a, provider, store).cycle()
    assert seen == ["/game/startup", "/game/gamedesign", "/game/trading/slots"]
    assert store.failures(store.key_for(a)) == 0 and not provider.needs_login
    assert provider.design is None and provider.book is None
    await provider.close()


@pytest.mark.parametrize("found", [[], ["BuildingDTO: level"], None])
async def test_new_game_version_is_checked_before_writes(live, store, monkeypatch, found):
    """Zgodna wersja pracuje dalej, a zmieniona lub niesprawdzona tylko czyta miasto."""
    now = int(time.time())
    asked, writes = [], []
    names = {"data": "a" * 32, "wasm": "b" * 32}

    async def changes(version, files, notify):
        asked.append((version, files))
        return found

    monkeypatch.setattr(compat, "changes", changes)

    def dispatch(req):
        if str(req.url) == GAME + "/":
            page = f'clientVersion = "9.9.9"; "/{"a" * 32}.data" "/{"b" * 32}.wasm"'
            return httpx.Response(200, text=page)
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=packet(now))
        if req.url.path == "/game/gamedesign":
            return httpx.Response(200, content=design())
        if req.url.path.startswith("/game/trading"):
            return httpx.Response(200, content=wrap(b"TradeOfferSlotsDTO", b"\x10\x00"))
        if req.url.path.startswith("/game/"):
            writes.append(req.url.path)
            return httpx.Response(202, content=f(5, 123))
        return portal(req)

    provider = Verified(live, SecretStr("local"), httpx.MockTransport(dispatch))
    runner = Runner(live, provider, store)
    assert await runner.cycle() and await runner.cycle()
    assert asked == [("9.9.9", names)] * 2
    assert bool(writes) is (found == [])
    row = store.db.execute("SELECT state FROM accounts").fetchone()
    assert row[0] == "scheduled" and store.stored(runner.key).buildings
    await provider.close()


async def test_conflict_after_migration_respects_hourly_login_limit(live, store, monkeypatch):
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    a = live.model_copy(update={"login_limit": 1, "renewal_delay": 60})
    provider = client(a, lambda req: httpx.Response(202, content=f(5, EXPIRED)), ReadOnly)
    runner = Runner(a, provider, store)
    key = runner.key
    store.finish(key, None, "session_taken")
    assert store.restore(a.model_copy(update={"renewal_delay": 0})) == (None, "session_taken")
    assert store.restore(a) == (now + 60, None)
    now += 60
    assert await runner.cycle() == now + 60
    now += 60
    assert await runner.cycle() == now + 3540
    assert store.restore(a) == (now + 3540, None)
    now += 3540
    assert await runner.cycle() == now + 60
    assert not store.failures(key)
    await provider.close()


async def test_conflict_can_still_require_manual_resume(live, store):
    a = live.model_copy(update={"renewal_delay": 0})
    provider = client(a, lambda req: httpx.Response(202, content=f(5, EXPIRED)), ReadOnly)
    assert await Runner(a, provider, store).cycle() is None
    assert store.restore(a) == (None, "session_taken")
    await provider.close()


async def test_login_limit_and_retry_after(live, store):
    def limited(req):
        return httpx.Response(503, headers={"Retry-After": "900"})

    # Długa przerwa serwera nie kończy pracy. Liczbę logowań ogranicza okno godzinowe.
    for attempt in range(live.login_limit + 2):
        provider = client(live, limited)
        due = await Runner(live, provider, store).cycle()
        assert due >= time.time() + (899 if attempt < live.login_limit else 3500)
        await provider.close()
    assert store.restore(live)[0]
    assert store.db.execute("SELECT COUNT(*) FROM logins").fetchone()[0] == live.login_limit


def test_partial_history(live, store):
    state, _ = prepare(packet(5000), None, live, 5000)
    key = identity(live)
    store.save(key, state)
    partial = state.model_copy(update={"resources": {"coins": 0}, "production": None})
    store.save(key, partial)
    history = store.stored(key)
    assert history.resources == {"coins": 0, "food": 2, "premium": 1}
    assert "resources.food" in history.stale and "production" in history.stale
    assert history.production == state.production and partial.production is None
    assert not history.offers
    store.save(key, state.model_copy(update={"production": []}))
    assert store.stored(key).production == []


async def test_read_trade_slots(live):
    account = live.model_copy(update={"modules": ("TradeManager",)})
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=packet(5000, ()))
        assert Fields(Fields(req.content).one(1)).number(1) > 0
        return httpx.Response(
            200, content=wrap(b"TradeOfferSlotsDTO", f(1, f(2, b"")) * 2 + f(2, 2))
        )

    p = client(account, handler)
    state = await p.sync()
    assert state.trade_slots == 2 and calls == ["/game/startup", "/game/trading/slots"]
    await p.close()


def test_har_report(live, tmp_path):
    import base64
    import json

    from rocbot.har import check

    def entry(op, raw, req=b"", status=200):
        return {
            "request": {
                "url": "https://eu3.riseofcultures.com/game/" + op,
                "method": "POST",
                "postData": {"text": req.decode("latin1")},
                "headers": [{"name": "x-clientversion", "value": VERSION}],
            },
            "response": {
                "status": status,
                "content": {
                    "mimeType": "application/x-protobuf",
                    "text": base64.b64encode(raw).decode(),
                    "encoding": "base64",
                },
            },
        }

    before = packet(5000)
    state, people = prepare(before, None, live, 5000)
    req = body(state.offers[0], people, f(1, 5000))
    lost = entry("startup", b"")
    del lost["response"]["content"]["text"]
    path = tmp_path / "test.har"
    path.write_text(
        json.dumps(
            {
                "log": {
                    "entries": [
                        entry("startup", before),
                        entry("production/collect-any-production", response(5000, (2, 3), 12), req),
                        entry("startup", packet(5000, (2, 3), 12)),
                        lost,
                        entry("production/queue", f(3, b"PRIVATE") + f(5, 1344618096), status=202),
                        entry("production/queue", f(5, 7), status=202),
                        entry("production/queue", f(5, EXPIRED)),
                        entry("startup", b"\xff", status=202),
                        entry("startup", b"", status=503),
                    ]
                }
            }
        )
    )
    report = check(path)
    assert report["odbiory"] == 1 and report["odpowiedzi_bez_treści"] == 1
    # Dwa odczyty tego samego miasta. Liczy się stan z ostatniego.
    assert report["synchronizacje"] == report["zgodna_wersja"] == 2
    assert (report["budynki"], report["produkcje"], report["pracownicy"]) == (1, 2, 4)
    assert [key for key in report if key.startswith("odmowa")] == [
        "odmowa production/queue: PRODUCTION_NO_FREE_PRODUCTION_SLOT",
        "odmowa production/queue: kod 7",
        "odmowa production/queue: REQUEST_SESSION_EXPIRED",
        "odmowa startup: HTTP 202, treść nieczytelna",
        "odmowa startup: HTTP 503",
    ]
    assert "PRIVATE" not in str(report)


def test_reject_incomplete_or_spent_premium(live):
    from rocbot.providers.production import offers

    state, _ = prepare(packet(5000), None, live, 5000)
    assert not offers(state.model_copy(update={"resources": {"food": 2}}), live, 5000)
    offer = state.offers[0]
    proof = evidence(response(5000, (2, 3), 12), offer, state, f(1, 5000))
    after, _ = prepare(packet(5000, (2, 3), 12), None, live, 5000)
    assert (
        verify(
            offer, proof, after.model_copy(update={"resources": dict(after.resources, premium=0)})
        )
        is None
    )


async def test_unavailable_definitions_only_disable_analysis(live):
    account = live.model_copy(update={"modules": ("CityOptimizer",)})

    def handler(req):
        raw = (
            packet(5000, ())
            if req.url.path == "/game/startup"
            else wrap(b"GameDesignResponse", f(1, b"version"))
        )
        return httpx.Response(200, content=raw)

    p = client(account, handler)
    assert (await p.sync()).workers == 1 and p.design is None
    await p.close()
