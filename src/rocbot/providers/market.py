"""Handel: nadwyżki na sprzedaż i braki do kupienia. Ceny i limity podaje katalog gry."""

import hashlib
import uuid
from dataclasses import dataclass, replace

from rocbot.models import Offer
from rocbot.policies import needed, shortages, urgency
from rocbot.protocol.names import (
    UUID,
    AcceptTradeOfferRequest,
    CityDTO,
    CreateOfferRequest,
    DynamicLimitDTO,
    DynamicLimitsDTO,
    GetGlobalTradeOffersRequest,
    GlobalOffersFilterDTO,
    GlobalTradeOffersDTO,
    LimitType,
    PlayerTradeOfferDTO,
    ResourceDTO,
    TradeOfferDTO,
    TradeOfferSlotDTO,
    TradeOfferState,
    WorkerDTO,
    WorkerLocationDTO,
    WorkerLocationType,
    WorkerType,
)
from rocbot.providers.wire import Fields, field, find_city, messages
from rocbot.validation import ProtocolError

TOKENS = "trade_tokens"
# Ile ofert pobrać i dla ilu najpilniejszych towarów szukać w jednym odczycie.
LISTINGS = 20
SEARCHES = 2
# Miejsce i handlarz są zajęte ponad godzinę, więc mniejsza część limitu na to nie zasługuje.
WORTH = 4


@dataclass(frozen=True)
class Listing:
    """Cudza oferta. Gra pozwala przyjąć tylko całość."""

    ref: str
    item: str
    quantity: int


def traders(data, city):
    """Wolni handlarze i miejsca, które po odbiorze zapłaty odpoczywają razem z handlarzem.

    Lista miejsc pokazuje odpoczywające miejsce jako puste, a próba wystawienia kończy się odmową.
    """
    free, resting = [], set()
    for row in map(Fields, find_city(data, city).many(CityDTO.WORKERS)):
        if row.number(WorkerDTO.TYPE) != WorkerType.TRADING:
            continue
        if WorkerDTO.LOCATION in row.items:
            place = Fields(row.one(WorkerDTO.LOCATION))
            if place.number(WorkerLocationDTO.TYPE) == WorkerLocationType.TRADING:
                resting.add(place.number(WorkerLocationDTO.NUMERIC_ID))
        elif WorkerDTO.RELEASE_AT not in row.items:
            free.append(Fields(row.one(WorkerDTO.ID)).text(UUID.VALUE))
    return tuple(free), resting


def limits(data, base):
    """Największa oferta i portfel żetonów. Technologie podnoszą wartości z katalogu."""
    result = dict(base)
    for name, raw in messages(data):
        if name == "DynamicLimitsDTO":
            for row in map(Fields, Fields(raw).many(DynamicLimitsDTO.LIMITS)):
                if most := row.number(DynamicLimitDTO.MAX):
                    result[row.number(DynamicLimitDTO.TYPE)] = most
    return result


def prepare(book, data, city, design):
    found = limits(data, design.limits)
    people, resting = traders(data, city)
    return replace(
        book,
        open=frozenset(book.free - resting),
        traders=people,
        rates=design.rates,
        most=found.get(LimitType.LIMIT_TRADING_GOODS, 0),
        purse=found.get(LimitType.LIMIT_TRADING_TOKENS, 0),
    )


def allowed(account, kind):
    return account.trade_limits == "AUTO" or bool(account.trade_limits.get(kind))


def wanted(state, account, book):
    """Towary do kupienia od najpilniejszego. To, co miasto wytwarza, bot robi sam."""
    if not allowed(account, "accept") or not book.traders or not state.resources.get(TOKENS):
        return []
    made = {r.target for b in state.buildings for r in b.recipes}
    lacking = shortages(state)
    names = [name for name in lacking if name in book.rates and name not in made]
    return sorted(names, key=lambda name: (urgency(lacking, name), name), reverse=True)[:SEARCHES]


def search(item, ts):
    return (
        field(GetGlobalTradeOffersRequest.GET_AT, ts)
        + field(GetGlobalTradeOffersRequest.LIMIT, LISTINGS)
        + field(
            GetGlobalTradeOffersRequest.FILTER,
            field(GlobalOffersFilterDTO.RESOURCE_ID, item.encode()),
        )
    )


def listings(raw, item):
    """Otwarte oferty szukanego towaru. Inne wiersze pomijamy, także gdy serwer je dołączy."""
    found = {}
    for name, payload in messages(raw):
        if name != "GlobalTradeOffersDTO":
            continue
        for entry in Fields(payload).many(GlobalTradeOffersDTO.OFFERS):
            row = Fields(Fields(entry).one(PlayerTradeOfferDTO.OFFER))
            goods = Fields(row.one(TradeOfferDTO.RESOURCE))
            quantity = goods.number(ResourceDTO.AMOUNT)
            if (
                goods.text(ResourceDTO.DEFINITION_ID) != item
                or row.number(TradeOfferDTO.STATE) != TradeOfferState.OPEN
                or row.number(TradeOfferDTO.IS_ALLIANCE_ONLY)
                or not 0 < quantity < 2**31
            ):
                continue
            ref = str(uuid.UUID(Fields(row.one(TradeOfferDTO.OFFER_ID)).text(UUID.VALUE)))
            found[ref] = Listing(ref, item, quantity)
    return found


def order(operation, target, quantity, key, **extra):
    digest = hashlib.sha256(":".join(map(str, (operation, target, quantity, *key))).encode())
    return Offer(
        operation=operation,
        target=target,
        quantity=quantity,
        request_id=digest.hexdigest(),
        workers=0,
        premium=False,
        purchase=False,
        **extra,
    )


def purchases(state, account, book):
    """Najmniejsza oferta, która pokrywa brak, a gdy takiej nie ma, największa z dostępnych."""
    lacking = shortages(state)
    money = state.resources.get(TOKENS, 0) - account.reserves.get(TOKENS, 0)
    for item in wanted(state, account, book):
        missing = lacking[item][1]
        # Stały partner daje zniżkę, więc to górna granica ceny.
        open_rows = [
            row
            for row in book.listings.values()
            if row.item == item and row.quantity * book.rates[item] <= money
        ]
        if open_rows:
            best = min(
                open_rows,
                key=lambda r: (r.quantity < missing, abs(r.quantity - missing), r.ref),
            )
            yield order(
                "buy",
                item,
                best.quantity,
                (best.ref,),
                recipe=best.ref,
                trade_type="accept",
                cost={TOKENS: best.quantity * book.rates[item]},
            )
            return


def surplus(state, account, book):
    """Zapas ponad potrzeby albo cele zapasów i ponad rezerwy."""
    total = needed(state)
    result = {}
    for item in book.rates:
        keep = max(total.get(item, 0), account.goals.get(item, 0)) + account.reserves.get(item, 0)
        if (spare := state.resources.get(item, 0) - keep) > 0:
            result[item] = spare
    return result


def sales(state, account, book):
    """Najcenniejsza nadwyżka, o ile zmieści się w portfelu żetonów."""
    if not allowed(account, "create") or not book.traders or not book.open or not book.most:
        return
    # Żetony ponad limit portfela przepadają. Licz też te, które czekają na odbiór.
    room = (
        book.purse
        - state.resources.get(TOKENS, 0)
        - sum(quantity * book.rates.get(item, 0) for item, quantity in book.posted.values())
    )
    options = []
    for item, spare in surplus(state, account, book).items():
        price = book.rates[item]
        amount = min(spare, book.most, room // price)
        amount -= amount % 10
        if amount * WORTH >= book.most:
            options.append((amount * price, item, amount))
    if options:
        _, item, amount = max(options)
        slot = min(book.open)
        key = (slot, state.resources[item], state.resources.get(TOKENS, 0))
        yield order("sell", item, amount, key, trade_type="create", cost={item: amount})


def report(state, account, book):
    """Stan handlu do dziennika, razem z powodem braku zakupu lub sprzedaży."""
    made = {r.target for b in state.buildings for r in b.recipes}
    lacking = shortages(state)
    buy = {k: v[1] for k, v in lacking.items() if k in book.rates and k not in made}
    spare = surplus(state, account, book)
    item = max(spare, key=lambda k: (spare[k] * book.rates[k], k), default=None)
    tokens = state.resources.get(TOKENS, 0)
    no_buy = no_sale = None
    if buy and not any(purchases(state, account, book)):
        if not allowed(account, "accept"):
            no_buy = "trade_off"
        elif not book.traders:
            no_buy = "no_traders"
        elif tokens - account.reserves.get(TOKENS, 0) <= 0:
            no_buy = "no_tokens"
        else:
            no_buy = "no_listing"
    if item and not any(sales(state, account, book)):
        if not allowed(account, "create"):
            no_sale = "trade_off"
        elif not book.traders:
            no_sale = "no_traders"
        elif not book.open:
            no_sale = "no_slot"
        else:
            no_sale = "too_little"
    return dict(
        tokens_now=tokens,
        traders=len(book.traders),
        slots_open=len(book.open),
        buy=buy,
        no_buy=no_buy,
        spare={item: spare[item]} if item else {},
        no_sale=no_sale,
        least=-(-book.most // WORTH),
    )


def offers(state, account, book):
    if not book or not book.rates or not state.resources or TOKENS not in state.resources:
        return
    yield from purchases(state, account, book)
    yield from sales(state, account, book)


def reference(offer):
    """Identyfikator własnej oferty. Nadaje go klient, tu wynika ze zlecenia."""
    return str(uuid.UUID(hex=offer.request_id[:32], version=4))


def body(offer, ts, book):
    if not book or not book.traders:
        raise ProtocolError("workers")
    trader = field(UUID.VALUE, book.traders[0].encode())
    if offer.operation == "buy":
        return (
            field(AcceptTradeOfferRequest.ACCEPTED_AT, ts)
            + field(AcceptTradeOfferRequest.OFFER_ID, field(UUID.VALUE, offer.recipe.encode()))
            + field(AcceptTradeOfferRequest.RESERVED_WORKER_IDS, trader)
        )
    if not book.open:
        raise ProtocolError("occupied")
    goods = field(ResourceDTO.DEFINITION_ID, offer.target.encode()) + field(
        ResourceDTO.AMOUNT, offer.quantity
    )
    row = (
        field(TradeOfferDTO.OFFER_ID, field(UUID.VALUE, reference(offer).encode()))
        + field(TradeOfferDTO.RESOURCE, goods)
        + field(TradeOfferDTO.CREATED_AT, ts)
        + field(TradeOfferDTO.STATE, int(TradeOfferState.OPEN))
    )
    slot = field(TradeOfferSlotDTO.SLOT, min(book.open)) + field(TradeOfferSlotDTO.OFFER, row)
    return field(CreateOfferRequest.SLOT, slot) + field(
        CreateOfferRequest.RESERVED_WORKER_IDS, trader
    )


def gone(raw):
    """Ktoś był szybszy. Gra odpowiada wtedy zwykłym komunikatem, a nie odmową."""
    return any(name == "TradeOfferAlreadyAcceptedDTO" for name, _ in messages(raw))


def confirmed(offer, previous, state, book):
    if offer.operation == "sell":
        return bool(book) and reference(offer) in book.posted
    now = state.resources or {}
    return now.get(TOKENS, 0) < previous[TOKENS] and (
        now.get(offer.target, 0) >= previous.get(offer.target, 0) + offer.quantity
    )
