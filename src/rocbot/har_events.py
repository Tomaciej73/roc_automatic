"""Łączenie operacji i potwierdzeń w jednym nagraniu. Wyjściem są wyłącznie liczniki."""

from collections import Counter

from rocbot.providers import collections, production, wire
from rocbot.providers.wire import Fields, messages, timestamp
from rocbot.validation import ProtocolError

BATTLE = ("battle/start", "battle/complete-wave", "battle/validate", "battle/finish")
BARRACKS = {
    "Unit_BronzeAge_Player_Swordsmen": "piechota_brąz",
    "Unit_BronzeAge_Player_CavalrySpearmen": "kawaleria_brąz",
    "Unit_BronzeAge_Player_Archers": "łucznicy_brąz",
    "Unit_MinoanEra_Player_CopisWarriors": "piechota_minojska",
}
TRACKED = {
    "trading/slots",
    "trading/create-offer",
    "wonder/finish-upgrade",
    "trading/collect-accepted-offer",
    "trading/global-offers",
    "trading/accept-offer",
    "production/cancel",
    "building/finish-upgrade",
    "building/sync",
    "inventory/sync-resources",
    "incident/spawn",
    "incident/seen",
    "incident/solve",
    "incident/sync",
    "incident/collect",
    *BATTLE,
    *production.PATHS.values(),
}


def building_id(b):
    return Fields(Fields(b.one(1)).one(1)).text(1)


def crew_for_incident(raw, ident):
    selected, free = set(), set()
    for person in map(Fields, raw.many(2)):
        if person.number(2):
            continue
        key = bytes(person.one(1))
        if set(person.items) <= {1, 2}:
            free.add(key)
        elif 3 in person.items:
            role = Fields(person.one(3))
            if set(role.items) == {1, 3} and role.number(1) == 2 and role.number(3) == ident:
                selected.add(key)
    return selected, free


class Observations:
    def __init__(self, report):
        self.report = report
        self.book = None
        self.global_offers = {}
        self.incidents = {}
        self.battle = None
        self.finished = {}
        self.created = {}

    def incident(self, path, req, rows, delta):
        if path == "incident/spawn" or path == "incident/seen":
            return
        ident = req.one(1, 0)
        clock = timestamp(req.one(2))
        if path == "incident/solve" and "WorkersPush" in rows:
            selected = {bytes(x) for x in req.many(3)}
            assigned, _ = crew_for_incident(rows["WorkersPush"], ident)
            if selected and selected == assigned and clock:
                self.incidents[ident] = (clock, assigned)
                self.report["incydenty_wysłano"] += 1
                self.report["incydenty_pracownicy"] += len(selected)
        elif path == "incident/sync" and ident in self.incidents and "WorkersPush" in rows:
            start, assigned = self.incidents[ident]
            busy, free = crew_for_incident(rows["WorkersPush"], ident)
            if not busy and assigned <= free and clock and clock >= start:
                self.report["incydenty_zwolniono"] += len(assigned)
                self.report["incydenty_do_synchronizacji_s"] += clock - start
                self.finished[ident] = clock
                del self.incidents[ident]
        elif path == "incident/collect" and ident in self.finished:
            city = rows.get("CityIncidentsDTO")
            if (
                city
                and city.text(1) == "City_Capital"
                and clock
                and clock >= self.finished[ident]
                and all(Fields(x).number(1) != ident for x in city.many(2))
                and "RewardsReceivedResponse" in rows
            ):
                self.report["incydenty_odebrano"] += 1
                if delta.get("research_points", 0) > 0:
                    self.report["incydenty_punkty_badań"] += delta["research_points"]
                del self.finished[ident]

    def trading(self, path, req, rows, delta, response):
        if path == "trading/slots":
            self.book = None
            self.report["odczyty_handlu"] += 1
            self.report["miejsca_handlowe"] = wire.trade_slots(response)
            try:
                self.book = collections.slots(response)
            except ProtocolError:
                return
            self.report["ostatnie_wolne_miejsca"] = len(self.book.free)
        elif path == "trading/create-offer" and self.book:
            slot = Fields(req.one(1))
            position = slot.number(1)
            offer = Fields(slot.one(2))
            asset = Fields(offer.one(2))
            ref = bytes(offer.one(1))
            item, quantity = asset.text(1), asset.number(2)
            if (
                position in self.book.free
                and offer.number(4) == 1
                and ref == rows["TradeOfferCreatedDTO"].one(1)
                and quantity
                and delta == {item: -quantity}
                and ref not in self.created
            ):
                self.book.free.remove(position)
                self.created[ref] = (item, quantity, position)
                self.report["wystawiono_ofert"] += 1
                if item == "iron_pendant":
                    self.report["wystawiono_iron_pendant"] += quantity
        elif path == "trading/collect-accepted-offer" and self.book:
            ref = bytes(req.one(2))
            if ref != rows["TradeOfferCollectedDTO"].one(1):
                return
            for key, sale in list(self.book.sales.items()):
                if sale.ref == ref and delta.get("trade_tokens", 0) > 0:
                    self.report["sprzedaże_odebrane"] += 1
                    self.report["sprzedaż_żetony"] += delta["trade_tokens"]
                    if sale.item == "iron_pendant":
                        self.report["sprzedano_iron_pendant"] += sale.quantity
                    if self.created.pop(ref, None) == (sale.item, sale.quantity, sale.position):
                        self.report["sprzedaże_od_wystawienia_do_zapłaty"] += 1
                    del self.book.sales[key]
                    self.book.free.add(sale.position)
                    break
        elif path == "trading/global-offers":
            self.global_offers = {}
            for item in rows["GlobalTradeOffersDTO"].many(1):
                record = Fields(Fields(item).one(2))
                goods = Fields(record.one(2))
                self.global_offers[bytes(record.one(1))] = (goods.text(1), goods.number(2))
        elif path == "trading/accept-offer":
            ref = bytes(req.one(2))
            if ref == rows["TradeOfferAcceptedDTO"].one(1) and ref in self.global_offers:
                item, amount = self.global_offers.pop(ref)
                if amount and delta.get(item) == amount and delta.get("trade_tokens", 0) < 0:
                    self.report["zakupy_globalne"] += 1
                    self.report["zakup_żetony"] -= delta["trade_tokens"]
                    if item == "marble_bust":
                        self.report["kupiono_marble_bust"] += amount

    def observe(self, path, request, response, state):
        req = Fields(request)
        parts = messages(response)
        kinds = Counter(n for n, _ in parts)
        rows = {
            n: Fields(r)
            for n, r in parts
            if n
            in {
                "WorkersPush",
                "CityIncidentsDTO",
                "RewardsReceivedResponse",
                "TradeOfferCollectedDTO",
                "TradeOfferCreatedDTO",
                "TradeOfferAcceptedDTO",
                "GlobalTradeOffersDTO",
                "BuildingDTO",
            }
        }
        delta = {}
        for name, raw in parts:
            if name == "InventoryUpdateDTO":
                delta.update(
                    {
                        k: v - state.resources[k]
                        for k, v in wire.inventory(raw).items()
                        if k in (state.resources or {})
                    }
                )
        if path.startswith("incident/"):
            self.incident(path, req, rows, delta)
        elif path.startswith("trading/"):
            self.trading(path, req, rows, delta, response)
        elif path == "wonder/finish-upgrade" and kinds["ReworkedWonderDTO"] == 1:
            if Fields(dict(parts)["ReworkedWonderDTO"]).one(1) == req.one(1):
                self.report["odebrane_ulepszenia_cudu"] += 1
        elif path in BATTLE:
            key = bytes(req.one(1 if path == "battle/validate" else 2))
            step = BATTLE.index(path)
            if step == 0:
                self.battle = (key, 0)
            if self.battle == (key, step) and kinds == {"VoidResponse": 1}:
                self.battle = (key, step + 1)
                if step == 3:
                    self.report["bitwy_bez_potwierdzonego_wyniku"] += 1
        elif path == "production/collect-any-production" and 4 in req.items:
            asset = req.text(4)
            if kinds["ReworkedWonderDTO"] == 1 and asset == "research_points":
                wonder = Fields(dict(parts)["ReworkedWonderDTO"])
                kind, raw = wire.unpack(req.one(1))
                job = Fields(wonder.one(6))
                if (
                    kind == "WonderProductionLocationDTO"
                    and Fields(raw).one(1) == wonder.one(1)
                    and job.one(3) == req.one(2)
                    and not job.number(7)
                    and delta.get(asset, 0) > 0
                ):
                    self.report["cud_punkty_badań"] += delta[asset]
            if (
                asset in {"coins", "food", "bronze_bracelet", "iron_pendant"}
                and delta.get(asset, 0) > 0
            ):
                self.report["przyrost_" + asset] += delta[asset]
        elif kinds["BuildingDTO"] == 1:
            b = rows["BuildingDTO"]
            uid = building_id(b)
            before = sorted(production.jobs_by_building(state)[uid], key=lambda j: j.position)
            after = sorted(map(Fields, b.many(6)), key=lambda j: j.number(6))
            if path == "production/cancel" and before and req.one(1) == production.location(uid):
                if [j.serial for j in before[1:]] == [j.number(1) for j in after]:
                    self.report["anulowano_pierwszy"] += 1
                    if not after:
                        self.report["opróżniono_kolejkę"] += 1
            elif path == "building/finish-upgrade":
                old = next((v for v in state.buildings if v.uid == uid), None)
                if old and old.level and b.number(18) > old.level:
                    self.report["odebrane_ulepszenia"] += 1
            elif path == "production/collect-any-production" and 4 not in req.items:
                if req.one(1) != production.location(uid):
                    return
                amounts, marks = collections.unit_rewards(response, uid, state.squad_slots.get(uid))
                if len(before) - len(after) == len(marks):
                    self.report["odbiory_wojska"] += 1
                    for typ, count in amounts.items():
                        if typ in BARRACKS:
                            self.report["odebrano_" + BARRACKS[typ]] += count
            elif path == "production/queue" and not before and after:
                entries = list(map(Fields, req.many(2)))
                recipe = after[0].text(2)
                if recipe not in collections.UNITS or len(entries) != len(after):
                    return
                people = {bytes(x) for x in entries[0].many(4)}
                if not people or any(
                    e.one(1) != production.location(uid)
                    or e.text(2) != recipe
                    or {bytes(x) for x in e.many(4)} != people
                    or j.text(2) != recipe
                    or j.number(6) != i
                    or j.number(14) != after[0].number(14)
                    for i, (e, j) in enumerate(zip(entries, after, strict=True))
                ):
                    return
                key = BARRACKS[collections.UNITS[recipe]]
                self.report["szkolenia_od_zera"] += 1
                self.report[key + "_zlecenia"] += len(after)
                self.report[key + "_czas_s"] = after[0].number(14)
                self.report[key + "_obsada"] = len(people)
                if all(j.number(10) for j in after):
                    self.report[key + "_jednostki"] += sum(j.number(10) for j in after)
                for asset in ("food", "coins"):
                    if delta.get(asset, 0) < 0:
                        self.report[key + "_koszt_" + asset] -= delta[asset]
