"""Sprzedaż nadwyżek i zakup braków. Ceny i limity pochodzą z katalogu."""

import struct
from dataclasses import replace
from types import SimpleNamespace

import pytest
from test_automation import START, auto, town, wants  # noqa: F401
from test_dynamic import any_dto
from test_eu import wrap

from rocbot.logging.messages import describe
from rocbot.policies import shortages
from rocbot.protocol.names import TradeOfferState, WorkerLocationType, WorkerType
from rocbot.protocol.schema import Schema, load
from rocbot.providers import collections, market, production, wire
from rocbot.providers.wire import field as f
from rocbot.tasks import TradeManager, needs

REF = "520722a0-9ee5-4abe-8fdb-cabdddb8eeec"
TRADER = "f0f01bee-4613-41da-946e-d21a166a4bca"
RATES = {"wool": 10, "iron": 15, "silk": 15}


def row(ref, item, amount, state=TradeOfferState.OPEN):
    goods = f(1, item) + f(2, amount)
    return f(1, f(1, ref.encode())) + f(2, goods) + f(3, f(1, 5)) + f(4, int(state))


def page(*rows):
    return wrap(b"GlobalTradeOffersDTO", b"".join(f(1, f(1, f(3, 1)) + f(2, r)) for r in rows))


@pytest.fixture
def shop():
    return collections.Slots(
        2, {0, 1}, {}, open=frozenset({0, 1}), traders=(TRADER,), rates=RATES, most=400, purse=40000
    )


@pytest.fixture
def rich(town):  # noqa: F811
    state, _ = town
    stock = {"coins": 10**6, "food": 10**6, "wool": 15, "iron": 0, "silk": 0, "trade_tokens": 3000}
    return state.model_copy(update={"resources": stock | {"premium": 5}})


@pytest.fixture
def trading(auto):  # noqa: F811
    return auto.model_copy(update={"trade_limits": "AUTO", "modules": ("TradeManager",)})


def stock(state, **change):
    return state.model_copy(update={"resources": state.resources | change})


def test_only_surplus_is_sold(rich, trading, shop):
    def sold(state, account=trading, book=shop):
        return [(o.target, o.quantity) for o in market.sales(state, account, book)]

    # Ulepszenie domu potrzebuje 15 wełny, badanie jeszcze 50 żelaza.
    state = wants(stock(rich, wool=335, iron=500), {"iron": 50})
    assert sold(state) == [("iron", 400)]
    assert sold(stock(state, iron=50)) == [("wool", 320)]
    # Dla setnej części limitu nie warto zajmować miejsca na godzinę.
    assert sold(stock(state, iron=50, wool=110)) == []
    kept = trading.model_copy(
        update={"goals": {"iron": 300}, "reserves": {"iron": 50, "wool": 300}}
    )
    assert sold(state, kept) == [("iron", 150)]
    # Portfel żetonów, miejsca, handlarze i ustawienia.
    assert sold(stock(state, trade_tokens=38000)) == [("wool", 200)]
    waiting = replace(shop, posted={REF: ("iron", 400)})
    assert sold(stock(state, trade_tokens=34000), book=waiting) == []
    for blocked in (dict(open=frozenset()), dict(traders=()), dict(most=0)):
        assert sold(state, book=replace(shop, **blocked)) == []
    assert sold(state, trading.model_copy(update={"trade_limits": {"accept": 3}})) == []


def test_shortage_is_bought_when_the_city_cannot_make_it(rich, trading, shop):
    state = wants(rich, {"silk": 80, "wool": 500, "ankh": 9})
    # Wełnę robi warsztat, a ankh nie ma ceny w katalogu.
    assert market.wanted(state, trading, shop) == ["silk"]
    sizes = {"a": 40, "b": 100, "c": 400, "d": 90}

    def bought(state=state, account=trading, **found):
        rows = {k: market.Listing(k, "silk", v) for k, v in found.items()}
        book = replace(shop, listings=rows)
        return [(o.recipe, o.cost) for o in market.purchases(state, account, book)]

    assert bought(**sizes) == [("d", {"trade_tokens": 1350})]
    assert bought(a=40, e=20) == [("a", {"trade_tokens": 600})]
    assert bought(c=400) == []
    saving = trading.model_copy(update={"reserves": {"trade_tokens": 2000}})
    assert bought(account=saving, **sizes) == [("a", {"trade_tokens": 600})]
    assert market.wanted(stock(state, silk=80), trading, shop) == []


def test_market_rows_are_filtered():
    other = "8dba38c1-bbdb-4c98-ba7c-8b8f890852b8"
    raw = page(
        row(REF, b"silk", 100),
        row(other, b"iron", 100),
        row(other, b"silk", 100, TradeOfferState.ACCEPTED),
        row(other, b"silk", 100) + f(6, 1),
    )
    assert market.listings(raw, "silk") == {REF: market.Listing(REF, "silk", 100)}
    asked = Schema(load()).decode("GetGlobalTradeOffersRequest", market.search("silk", f(1, 5)))
    assert asked["filter"] == {"resource_id": "silk"} and asked["limit"] > 0


def test_requests_and_proof(rich, trading, shop):
    state = wants(stock(rich, iron=500), {"silk": 80})
    (sell,) = market.sales(state, trading, shop)
    sent = Schema(load()).decode("CreateOfferRequest", collections.body(sell, f(1, 9), shop))
    ref = market.reference(sell)
    assert sent["slot"]["offer"]["resource"] == {"definition_id": "iron", "amount": 400}
    assert sent["slot"]["offer"]["offer_id"] == {"value": ref} and len(ref) == 36
    assert sent["reserved_worker_ids"] == [{"value": TRADER}]
    raw = wrap(b"VoidResponse", b"") + wrap(b"TradeOfferCreatedDTO", f(1, f(1, ref.encode())))
    proof = collections.evidence(raw, sell, state, shop)
    assert collections.verify(sell, proof, state, shop) is None
    posted = replace(shop, posted={ref: ("iron", 400)})
    assert collections.verify(sell, proof, state, posted).outcome == "confirmed"

    book = replace(shop, listings={REF: market.Listing(REF, "silk", 100)})
    (buy,) = market.purchases(state, trading, book)
    sent = Schema(load()).decode("AcceptTradeOfferRequest", collections.body(buy, f(1, 9), book))
    assert sent["offer_id"] == {"value": REF}
    proof = collections.evidence(wrap(b"VoidResponse", b""), buy, state, book)
    assert collections.verify(buy, proof, state, book) is None
    after = stock(state, silk=100, trade_tokens=1500)
    assert collections.verify(buy, proof, after, book).gained == {"silk": 100}
    assert market.gone(wrap(b"TradeOfferAlreadyAcceptedDTO", f(1, f(1, REF.encode()))))


def test_trade_needs_no_manual_prices(rich, trading, shop):
    state = wants(stock(rich, iron=500), {"silk": 80})
    book = replace(shop, listings={REF: market.Listing(REF, "silk", 100)})
    found = [*production.offers(state, trading, START), *market.offers(state, trading, book)]
    ready = state.model_copy(update={"offers": found, "tradable": ["iron", "silk", "wool"]})
    assert [o.operation for o in TradeManager().select(trading, ready)] == ["buy", "sell"]
    lacking = {r["item"]: r for r in needs(ready, shortages(ready))}
    assert lacking["silk"]["market"] and not lacking["silk"]["made"]


def test_prices_and_limits_come_from_the_catalog():
    trait = any_dto(b"TradingTraitDTO", b"\x0d" + struct.pack("<f", 2.5))
    assert wire.trade_rate(f(1, b"toga") + f(2, trait)) == {"toga": 25}
    assert (
        wire.trade_rate(f(1, b"DYN|Good1") + f(2, trait)) == {} == wire.trade_rate(f(1, b"deben"))
    )
    base = wire.trade_limit(f(1, b"LimitTradingGoods") + f(2, 400))
    base |= wire.trade_limit(f(1, b"LimitTradingTokens") + f(2, 40000))
    raised = wrap(b"DynamicLimitsDTO", f(1, f(1, 500) + f(3, 1)))
    assert market.limits(wrap(b"DynamicLimitsDTO", b""), base) == {0: 40000, 1: 400}
    assert market.limits(raised, base) == {0: 40000, 1: 500}


def test_slot_rests_together_with_its_trader(shop):
    def trader(name, rest=b""):
        return f(5, f(1, f(1, name)) + f(2, int(WorkerType.TRADING)) + rest)

    place = f(1, int(WorkerLocationType.TRADING))
    back = f(4, f(1, 9000))
    # Układ z odczytu gry: miejsce 1 odpoczywa, kupujący wraca, jeden handlarz jest wolny.
    rows = trader(b"a", f(3, place + f(3, 1)) + back) + trader(b"b", back) + trader(b"c")
    city = wrap(b"CityDTO", f(2, b"City_Capital") + f(3, b"City_Capital") + rows)
    design = SimpleNamespace(rates=RATES, limits={0: 40000, 1: 400})
    book = market.prepare(shop, city, "City_Capital", design)
    # Miejsce nadal jest puste, więc odbiór zapłaty da się potwierdzić.
    assert book.free == {0, 1} and book.open == {0} and book.traders == ("c",) and book.most == 400


def test_log_says_why_nothing_was_traded(rich, trading, shop):
    state = wants(rich, {"silk": 80})

    def why(state=state, account=trading, book=shop):
        row = market.report(state, account, book)
        line = describe(
            dict(module="TradeManager", operation="market", result="analyzed", details=row), None
        )
        return row["no_buy"], row["no_sale"], line

    assert why()[:2] == ("no_listing", None)
    poor = stock(state, trade_tokens=0, iron=60)
    buy, sale, line = why(poor)
    assert (buy, sale) == ("no_tokens", "too_little")
    assert "silk 80 (brak żetonów)" in line and "iron 60" in line and "od 100 szt." in line
    assert why(poor, trading.model_copy(update={"trade_limits": {}}))[:2] == ("trade_off",) * 2
    assert why(poor, book=replace(shop, traders=()))[:2] == ("no_traders",) * 2
    assert why(poor, book=replace(shop, open=frozenset()))[1] == "no_slot"
    offer = {REF: market.Listing(REF, "silk", 100)}
    assert why(book=replace(shop, listings=offer))[0] is None
