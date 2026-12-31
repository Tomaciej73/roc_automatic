"""Łączenie operacji i potwierdzeń w jednym nagraniu. Wyjściem są wyłącznie liczniki."""

from collections import Counter

from rocbot.protocol.names import (
    UUID,
    AcceptTradeOfferRequest,
    BattleResult,
    BattleState,
    BuildingDTO,
    BuildingIdDTO,
    CityIncidentsDTO,
    CollectAcceptedTradeOfferRequest,
    CompleteBattleWaveRequest,
    CreateOfferRequest,
    FinishWonderUpgradeRequest,
    GlobalTradeOffersDTO,
    IncidentDTO,
    PlayerTradeOfferDTO,
    ProductionCancelRequest,
    ProductionCollectRequest,
    ProductionDTO,
    ProductionQueueMultipleRequest,
    ProductionQueueRequest,
    ReceivedRewardDTO,
    ResourceDTO,
    ResourceRewardDTO,
    RewardsReceivedResponse,
    ReworkedWonderDTO,
    SolveIncidentRequest,
    StartBattleRequest,
    TradeOfferAcceptedDTO,
    TradeOfferCollectedDTO,
    TradeOfferCreatedDTO,
    TradeOfferDTO,
    TradeOfferSlotDTO,
    TradeOfferState,
    UnitCasualtiesDTO,
    ValidateBattleLogRequest,
    WonderProductionLocationDTO,
    WorkerDTO,
    WorkerLocationDTO,
    WorkerLocationType,
    WorkersPush,
)
from rocbot.providers import collections, production, wire
from rocbot.providers.wire import Fields, messages, timestamp
from rocbot.validation import ProtocolError

BATTLE = ("battle/start", "battle/complete-wave", "battle/validate", "battle/finish")
OUTCOMES = {BattleState.WON: "bitwy_wygrane", BattleState.LOST: "bitwy_przegrane"}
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
    return Fields(Fields(b.one(BuildingDTO.ID)).one(BuildingIdDTO.ID)).text(UUID.VALUE)


def crew_for_incident(raw, ident):
    selected, free = set(), set()
    for person in map(Fields, raw.many(WorkersPush.WORKERS)):
        if person.number(WorkerDTO.TYPE):
            continue
        key = bytes(person.one(WorkerDTO.ID))
        if set(person.items) <= {WorkerDTO.ID, WorkerDTO.TYPE}:
            free.add(key)
        elif WorkerDTO.LOCATION in person.items:
            role = Fields(person.one(WorkerDTO.LOCATION))
            if (
                set(role.items) == {WorkerLocationDTO.TYPE, WorkerLocationDTO.NUMERIC_ID}
                and role.number(WorkerLocationDTO.TYPE) == WorkerLocationType.INCIDENT
                and role.number(WorkerLocationDTO.NUMERIC_ID) == ident
            ):
                selected.add(key)
    return selected, free


class Observations:
    def __init__(self, report):
        self.report = report
        self.book = None
        self.global_offers = {}
        self.incidents = {}
        self.battle = None
        self.outcome, self.losses = None, 0
        self.finished = {}
        self.created = {}

    def fight(self, path, req, accepted):
        """Wynik i straty podaje klient w complete-wave. Serwer tylko potwierdza przyjęcie."""
        # Pozostałe trzy żądania bitwy mają battle_id w tym samym polu co StartBattleRequest.
        key = bytes(
            req.one(
                ValidateBattleLogRequest.BATTLE_ID
                if path == "battle/validate"
                else StartBattleRequest.BATTLE_ID
            )
        )
        step = BATTLE.index(path)
        if step == 0:
            self.battle, self.outcome, self.losses = (key, 0), None, 0
        next_wave = step == 1 and self.battle == (key, 2)
        if not accepted or not (next_wave or self.battle == (key, step)):
            return
        self.battle = (key, step + 1)
        if step == 1:
            result = Fields(req.one(CompleteBattleWaveRequest.RESULT, default=b""))
            self.outcome = OUTCOMES.get(result.number(BattleResult.STATE))
            self.losses += sum(
                Fields(row).number(UnitCasualtiesDTO.AMOUNT)
                for row in req.many(CompleteBattleWaveRequest.CASUALTIES)
            )
        elif step == 3:
            self.report[self.outcome or "bitwy_bez_wyniku"] += 1
            self.report["bitwy_straty"] += self.losses

    def incident(self, path, req, rows):
        if path == "incident/spawn" or path == "incident/seen":
            return
        # SyncIncidentRequest i CollectIncidentRequest mają te same numery id i czasu.
        ident = req.one(SolveIncidentRequest.ID, 0)
        clock = timestamp(req.one(SolveIncidentRequest.STARTED_AT))
        if path == "incident/solve" and "WorkersPush" in rows:
            selected = {bytes(x) for x in req.many(SolveIncidentRequest.RESERVED_WORKER_IDS)}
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
                and city.text(CityIncidentsDTO.CITY_DEFINITION_ID) == "City_Capital"
                and clock
                and clock >= self.finished[ident]
                and all(
                    Fields(x).number(IncidentDTO.ID) != ident
                    for x in city.many(CityIncidentsDTO.INCIDENTS)
                )
                and "RewardsReceivedResponse" in rows
            ):
                self.report["incydenty_odebrano"] += 1
                # Saldo punktów badań rośnie też samo co godzinę, więc liczy się tylko nagroda.
                for item in rows["RewardsReceivedResponse"].many(RewardsReceivedResponse.REWARDS):
                    kind, value = wire.unpack(Fields(item).one(ReceivedRewardDTO.REWARD))
                    reward = Fields(value)
                    if (
                        kind == "ResourceRewardDTO"
                        and reward.text(ResourceRewardDTO.RESOURCE) == "research_points"
                    ):
                        self.report["incydenty_punkty_badań"] += reward.number(
                            ResourceRewardDTO.AMOUNT
                        )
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
            slot = Fields(req.one(CreateOfferRequest.SLOT))
            position = slot.number(TradeOfferSlotDTO.SLOT)
            offer = Fields(slot.one(TradeOfferSlotDTO.OFFER))
            asset = Fields(offer.one(TradeOfferDTO.RESOURCE))
            ref = bytes(offer.one(TradeOfferDTO.OFFER_ID))
            item, quantity = asset.text(ResourceDTO.DEFINITION_ID), asset.number(ResourceDTO.AMOUNT)
            if (
                position in self.book.free
                and offer.number(TradeOfferDTO.STATE) == TradeOfferState.OPEN
                and ref == rows["TradeOfferCreatedDTO"].one(TradeOfferCreatedDTO.OFFER_ID)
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
            ref = bytes(req.one(CollectAcceptedTradeOfferRequest.OFFER_ID))
            if ref != rows["TradeOfferCollectedDTO"].one(TradeOfferCollectedDTO.OFFER_ID):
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
            for item in rows["GlobalTradeOffersDTO"].many(GlobalTradeOffersDTO.OFFERS):
                record = Fields(Fields(item).one(PlayerTradeOfferDTO.OFFER))
                goods = Fields(record.one(TradeOfferDTO.RESOURCE))
                self.global_offers[bytes(record.one(TradeOfferDTO.OFFER_ID))] = (
                    goods.text(ResourceDTO.DEFINITION_ID),
                    goods.number(ResourceDTO.AMOUNT),
                )
        elif path == "trading/accept-offer":
            ref = bytes(req.one(AcceptTradeOfferRequest.OFFER_ID))
            if (
                ref == rows["TradeOfferAcceptedDTO"].one(TradeOfferAcceptedDTO.OFFER_ID)
                and ref in self.global_offers
            ):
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
            self.incident(path, req, rows)
        elif path.startswith("trading/"):
            self.trading(path, req, rows, delta, response)
        elif path == "wonder/finish-upgrade" and kinds["ReworkedWonderDTO"] == 1:
            if Fields(dict(parts)["ReworkedWonderDTO"]).one(
                ReworkedWonderDTO.DEFINITION
            ) == req.one(FinishWonderUpgradeRequest.WONDER_DEFINITION_ID):
                self.report["odebrane_ulepszenia_cudu"] += 1
        elif path in BATTLE:
            self.fight(path, req, kinds == {"VoidResponse": 1})
        elif (
            path == "production/collect-any-production"
            and ProductionCollectRequest.RESOURCE_DEFINITION_IDS in req.items
        ):
            asset = req.text(ProductionCollectRequest.RESOURCE_DEFINITION_IDS)
            if kinds["ReworkedWonderDTO"] == 1 and asset == "research_points":
                wonder = Fields(dict(parts)["ReworkedWonderDTO"])
                kind, raw = wire.unpack(req.one(ProductionCollectRequest.LOCATIONS))
                job = Fields(wonder.one(ReworkedWonderDTO.PRODUCTIONS))
                if (
                    kind == "WonderProductionLocationDTO"
                    and Fields(raw).one(WonderProductionLocationDTO.DEFINITION_ID)
                    == wonder.one(ReworkedWonderDTO.DEFINITION)
                    and job.one(ProductionDTO.STARTED_AT)
                    == req.one(ProductionCollectRequest.COLLECTED_AT)
                    and not job.number(ProductionDTO.IS_COMPLETE)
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
            after = sorted(wire.productions(b), key=lambda j: j.number(ProductionDTO.SLOT))
            if (
                path == "production/cancel"
                and before
                and req.one(ProductionCancelRequest.LOCATION) == production.location(uid)
            ):
                if [j.serial for j in before[1:]] == [j.number(ProductionDTO.ID) for j in after]:
                    self.report["anulowano_pierwszy"] += 1
                    if not after:
                        self.report["opróżniono_kolejkę"] += 1
            elif path == "building/finish-upgrade":
                old = next((v for v in state.buildings if v.uid == uid), None)
                if old and old.level and b.number(BuildingDTO.LEVEL) > old.level:
                    self.report["odebrane_ulepszenia"] += 1
            elif (
                path == "production/collect-any-production"
                and ProductionCollectRequest.RESOURCE_DEFINITION_IDS not in req.items
            ):
                if req.one(ProductionCollectRequest.LOCATIONS) != production.location(uid):
                    return
                amounts, marks = collections.unit_rewards(response, uid, state.squad_slots.get(uid))
                if len(before) - len(after) == len(marks):
                    self.report["odbiory_wojska"] += 1
                    for typ, count in amounts.items():
                        if typ in BARRACKS:
                            self.report["odebrano_" + BARRACKS[typ]] += count
            elif path == "production/queue" and not before and after:
                entries = list(
                    map(Fields, req.many(ProductionQueueMultipleRequest.QUEUED_PRODUCTIONS))
                )
                recipe = after[0].text(ProductionDTO.DEFINITION_ID)
                if recipe not in collections.UNITS or len(entries) != len(after):
                    return
                people = {
                    bytes(x) for x in entries[0].many(ProductionQueueRequest.RESERVED_WORKER_IDS)
                }
                if not people or any(
                    e.one(ProductionQueueRequest.LOCATION) != production.location(uid)
                    or e.text(ProductionQueueRequest.DEFINITION_ID) != recipe
                    or {bytes(x) for x in e.many(ProductionQueueRequest.RESERVED_WORKER_IDS)}
                    != people
                    or j.text(ProductionDTO.DEFINITION_ID) != recipe
                    or j.number(ProductionDTO.SLOT) != i
                    or j.number(ProductionDTO.DURATION) != after[0].number(ProductionDTO.DURATION)
                    for i, (e, j) in enumerate(zip(entries, after, strict=True))
                ):
                    return
                key = BARRACKS[collections.UNITS[recipe]]
                self.report["szkolenia_od_zera"] += 1
                self.report[key + "_zlecenia"] += len(after)
                self.report[key + "_czas_s"] = after[0].number(ProductionDTO.DURATION)
                self.report[key + "_obsada"] = len(people)
                if all(j.number(ProductionDTO.AMOUNT) for j in after):
                    self.report[key + "_jednostki"] += sum(
                        j.number(ProductionDTO.AMOUNT) for j in after
                    )
                for asset in ("food", "coins"):
                    if delta.get(asset, 0) < 0:
                        self.report[key + "_koszt_" + asset] -= delta[asset]
