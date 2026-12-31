"""Numery z klienta 1.153.0. Plik tworzy rocbot.protocol.extract."""

from enum import IntEnum


class AcceptTradeOfferRequest:
    ACCEPTED_AT = 1
    OFFER_ID = 2
    RESERVED_WORKER_IDS = 3


class ActionComponentDTO:
    REQUIREMENTS = 1
    RESOURCE_CHANGES = 2
    REWARDS = 3
    DYNAMIC_CHANGE_DEFINITION_ID = 4
    COSTS = 5
    DYNAMIC_GOODS = 6


class AllianceCityDTO:
    ID = 1
    DEFINITION_ID = 2
    VERSION = 3
    ALLIANCE_ID = 4


class AllianceProductionDTO:
    ID = 1
    DEFINITION_ID = 2
    VERSION = 3
    ALLIANCE_QUARTER_ID = 4
    PROCESS_ID = 7
    PREMIUM_SLOTS = 6


class Any:
    TYPE_URL = 1
    VALUE = 2


class BuildingDTO:
    ID = 1
    DEFINITION_ID = 2
    CITY_ID = 13
    X = 4
    Y = 5
    PRODUCTIONS = 6
    CONSTRUCTION = 7
    ROTATION = 9
    UPGRADE = 10
    SLOTS = 11
    BOUGHT_SLOTS = 12
    CUSTOMIZATION_DEFINITION_ID = 15
    CUSTOMIZATION_APPLIED_AT = 16
    AGE = 17
    LEVEL = 18
    PRODUCED_HAPPINESS = 19
    IS_REBUILD = 20
    HAPPINESS_CHANGES = 21
    SELECTED_SKIN_ID = 23
    DISPLAY_MODE = 24


class BuildingDefinitionDTO:
    ID = 1
    TYPE = 2
    GROUP = 10
    WIDTH = 3
    HEIGHT = 4
    COMPONENTS = 5
    CITIES = 7
    FREE_PRODUCTION_SLOTS = 8
    AGE = 9
    HAPPINESS_EFFECTS = 11
    LEVEL = 12
    EXPANSION_SUB_TYPE = 14
    LEVEL_PER_AGE = 15


class BuildingIdDTO:
    ID = 1


class BuildingProductionLocationDTO:
    BUILDING_ID = 1


class ChestEventDTO:
    EVENT_DEFINITION_ID = 1
    START_AT = 2
    END_AT = 3
    CHESTS = 4
    DAILY_SPECIAL = 5
    DAILY_LOGIN = 8
    EVENT_DAY = 7
    EVENT_RANKING_DEFINITION = 12
    HAS_SEEN_TUTORIAL = 13


class CityDTO:
    ID = 1
    DEFINITION_ID = 2
    NAME = 3
    BUILDINGS = 4
    WORKERS = 5
    GRID = 6
    BUILDING_LIMITS = 7
    EXPANSION_INFO = 8


class CityIncidentsDTO:
    CITY_DEFINITION_ID = 1
    INCIDENTS = 2
    SPAWN_TIMER_STARTED_AT = 3


class CollectAcceptedTradeOfferRequest:
    COLLECTED_AT = 1
    OFFER_ID = 2


class CommanderDTO:
    DEFINITION_ID = 1


class CommandersDTO:
    UNLOCKED = 1
    DECK = 2


class CreateOfferRequest:
    SLOT = 1
    RESERVED_WORKER_IDS = 2
    IS_TUTORIAL = 3


class CultureComponentDTO:
    ID = 1
    RANGE = 2
    POINTS = 3
    DYNAMIC_POINTS_DEFINITION_ID = 4
    DYNAMIC_RANGE_DEFINITION_ID = 5
    LUA_POINTS_DEFINITION_ID = 6
    LUA_RANGE_DEFINITION_ID = 7


class DailyBonusDTO:
    ENTITY_ID = 1
    DEFINITION = 2
    COLLECTED = 3
    LAST_COLLECT = 4
    COMPLETED = 5


class DailyBonusPush:
    BONUSES = 1


class Duration:
    SECONDS = 1
    NANOS = 2


class FinishUpgradeRequest:
    BUILDING_ID = 1
    STARTED_AT = 2


class FinishWonderUpgradeRequest:
    WONDER_DEFINITION_ID = 1
    FINISHED_AT = 2


class GameDesignRequest:
    CHECKSUM = 1


class GameDesignResponse:
    CHECKSUM = 1
    CONTENT = 2
    SERVER_VERSION = 3


class GetCityRequest:
    CITY_ID = 1
    GET_AT = 2
    CITY_DEFINITION_ID = 3


class GetSlotsRequest:
    GET_AT = 1


class GlobalTradeOffersDTO:
    OFFERS = 1


class GridAreaDTO:
    CITY_ID = 1
    X = 2
    Y = 3
    WIDTH = 6
    HEIGHT = 7
    UNLOCKING_TYPE = 4
    CONSTRUCTION = 5
    ID = 8
    CONSTRUCTION_COMPLETED = 9
    EXPANSION_DEFINITION_ID = 10
    PAID_RESOURCES = 11


class HappinessChangeDTO:
    AT = 1
    CHANGE = 2


class HappinessEffectDTO:
    HAPPINESS = 1
    EFFECT = 2
    LUA_HAPPINESS_DEFINITION_ID = 3


class IncidentDTO:
    ID = 1
    DEFINITION_ID = 2
    CITY_DEFINITION_ID = 3
    SPOT = 4
    STATE = 5
    SPAWNED_AT = 6
    SOLVING_STARTED_AT = 7
    DESPAWN_AT_OVERRIDE = 8


class InventoryDTO:
    ENTRIES = 1


class InventoryEntryDTO:
    DEFINITION = 1
    AMOUNT = 2
    TRAITS = 3


class InventoryUpdateDTO:
    ENTRIES = 1


class MapEntry:
    KEY = 1
    VALUE = 2


class PlayerDTO:
    ID = 1
    USERNAME = 2
    DISPLAY_NAME = 3
    UNLOCKED_CITIES = 4
    PLAYER_SPECIFIC = 5
    CURRENT_AGE = 6
    CURRENT_CONTINENT = 7
    RANDOM_SEED = 8
    FINISHED_TUTORIALS = 9
    REGISTRATION_DATE = 10
    LAST_LOGIN = 11
    PORTRAIT_ID = 12
    RECEIVES_ALLIANCE_INVITES = 13
    RECEIVES_FRIEND_INVITES = 14
    IS_PAYER = 15
    PORTRAIT_FRAME_ID = 16
    ATH_OPTED_OUT = 17


class PlayerEncountersSeasonDTO:
    SEASON_ID = 1
    COMMANDER_DEFINITION_ID = 2
    START_AT = 3
    END_AT = 4


class PlayerIncidentsDTO:
    CITY_INCIDENTS = 1


class PlayerTradeOfferDTO:
    TRADE_PARTNER = 1
    OFFER = 2
    IS_NPC = 3


class ProductionCancelRequest:
    LOCATION = 1
    SLOT = 2
    CANCELED_AT = 3


class ProductionCollectRequest:
    LOCATIONS = 1
    COLLECTED_AT = 2
    TYPE = 3
    RESOURCE_DEFINITION_IDS = 4


class ProductionCollectType(IntEnum):
    ALL = 0
    BUILDING = 1
    CUSTOMIZATION = 2


class ProductionComponentDTO:
    ID = 1
    TYPE = 2
    AUTO = 3
    PRODUCED_RESOURCES = 4
    PRODUCED_DYNAMIC_ACTION_CHANGE_DEFINITION_ID = 12
    DURATION = 5
    MIN_COLLECTION_PERIOD = 6
    RESOURCE_CHANGES_ON_START = 8
    CHANGES_DYNAMIC_ACTION_CHANGE_DEFINITION_ID = 13
    EARLY_COLLECTABLE = 9
    PRODUCED_UNITS = 10
    SKIP_PRICE_PER_MINUTE = 11
    BEHAVIOURS = 14
    FINISH = 15
    COSTS = 16
    DYNAMIC_DURATION_DEFINITION_ID = 17
    PRODUCTION_INDEX = 18
    DYNAMIC_GOODS = 19


class ProductionDTO:
    ID = 1
    DEFINITION_ID = 2
    STARTED_AT = 3
    PRODUCTION_TYPE = 4
    SLOT = 6
    IS_COMPLETE = 7
    IS_STARTED = 8
    AMOUNT = 10
    SOURCE = 13
    DURATION = 14


class ProductionQueueMultipleRequest:
    STARTED_AT = 1
    QUEUED_PRODUCTIONS = 2
    TOTAL_INVESTED_PREMIUM = 3


class ProductionQueueRequest:
    LOCATION = 1
    DEFINITION_ID = 2
    STARTED_AT = 3
    RESERVED_WORKER_IDS = 4
    INVESTED_PREMIUM = 5


class ProductionType(IntEnum):
    BASE = 0
    WORKER = 1
    CULTURE = 2
    UNIT = 3


class QuestlineDTO:
    ID = 1
    DEFINITION_ID = 2
    STATE = 3
    QUEST_COMPONENT_ID = 4
    PROGRESS = 5
    LAST_UPDATED = 6
    ACCEPTED_AT = 7


class ReceivedRewardDTO:
    REWARD = 1
    PARENTS = 2
    SOURCE = 3


class RequiredWorkerDTO:
    AMOUNT = 1
    TYPE = 2
    DYNAMIC_VALUE_DEFINITION_ID = 3
    DYNAMIC_LUA_SCRIPT = 4


class RequiredWorkersDTO:
    AMOUNT = 1
    TYPE = 2
    DYNAMIC_VALUE_DEFINITION_ID = 3
    REQUIRED_WORKERS = 4
    DYNAMIC_LUA_SCRIPT = 5


class ResearchStateDTO:
    TECHNOLOGIES = 1


class ResourceDTO:
    DEFINITION_ID = 1
    AMOUNT = 2
    TRAITS = 3
    DYNAMIC_AMOUNT = 4


class ResourceDefinitionDTO:
    ID = 1
    TRAITS = 2
    RESOURCE_TYPE = 3
    AGE = 4
    CITIES = 5
    ORDER = 6
    GROUP = 7


class RewardsReceivedResponse:
    REWARDS = 2
    FEATURE = 3


class ReworkedWonderDTO:
    DEFINITION = 1
    IS_ACTIVE = 2
    LEVEL = 3
    CONTRIBUTIONS = 4
    SLOT = 5
    FRONTEND_ID = 7
    PRODUCTIONS = 6
    UPGRADE = 11
    IS_UPGRADING = 9
    SOURCE = 10
    IS_FAVORITE = 12
    CONTRIBUTIONS_VERSION = 13


class ReworkedWondersDTO:
    WONDERS = 1


class SeasonPassDefinitionDTO:
    ID = 1
    EVENT = 2
    RESOURCE_DEFINITION_ID = 3
    CHECKPOINTS = 4
    SHOP_OFFER_DEFINITION_ID = 5
    POOL_SELECTOR_IDS = 6
    IS_ENDLESS = 7
    COST_INCREASE = 8


class SeasonPassEventDTO:
    ID = 7
    DEFINITION = 1
    START_AT = 2
    END_AT = 3
    STATE = 4
    IS_NEW = 6
    EVENT_DAY = 8
    NEXT_SEASON_START = 9


class SolveIncidentRequest:
    ID = 1
    STARTED_AT = 2
    RESERVED_WORKER_IDS = 3


class StartBattleRequest:
    STARTED_AT = 1
    BATTLE_ID = 2
    DATA = 3
    LOCATION = 4


class TechnologyDTO:
    ID = 1
    DEFINITION_ID = 2
    STATE = 3
    RESOURCES = 4


class Timestamp:
    SECONDS = 1
    NANOS = 2


class TradeOfferAcceptedDTO:
    OFFER_ID = 1
    RELATIONSHIP_LEVEL_BEFORE = 2
    RELATIONSHIP_LEVEL_AFTER = 3


class TradeOfferCollectedDTO:
    OFFER_ID = 1
    RELATIONSHIP_LEVEL_BEFORE = 2
    RELATIONSHIP_LEVEL_AFTER = 3


class TradeOfferCreatedDTO:
    OFFER_ID = 1


class TradeOfferDTO:
    OFFER_ID = 1
    RESOURCE = 2
    CREATED_AT = 3
    STATE = 4
    ACCEPTED_PLAYER = 5
    IS_ALLIANCE_ONLY = 6


class TradeOfferSlotDTO:
    SLOT = 1
    OFFER = 2


class TradeOfferSlotsDTO:
    SLOTS = 1
    AVAILABLE_SLOTS = 2
    BOUGHT_SLOTS = 3


class TradeOfferState(IntEnum):
    EMPTY = 0
    OPEN = 1
    ACCEPTED = 2


class TreasureHuntDTO:
    CURRENT_PHASE = 1
    AGE = 2
    POSITION = 3
    SEED = 4
    NEXT_HUNT_PHASE_AT = 5
    NEXT_REST_PHASE_AT = 6
    IS_NEW_PARTICIPATION = 7
    BOUGHT_ATTEMPTS = 9
    DIFFICULTY = 10
    ENCOUNTERS_SOLVED_BY_ALLIANCE = 11
    LAST_COLLECTED_CHECKPOINT_CHEST = 12
    CURRENT_GROUP_RANKING_RANK = 13
    LAST_GROUP_RANKING_RANK = 14
    HAS_COLLECTED_GROUP_RANKING_CHEST = 15
    GROUP_RANKING_SEED = 16
    SOLVED_ENCOUNTERS = 17


class UUID:
    VALUE = 1


class UnitRewardDTO:
    BASE_DATA = 1
    UNIT = 2
    AMOUNT = 3


class UnitSquadDTO:
    UNIT_DEFINITION_ID = 1
    AMOUNT = 2
    STATIONED_BUILDING = 3
    RESERVED_UNIT = 4
    UNIT_ID = 5


class UnitStationedBuildingDTO:
    CITY_ID = 1
    BUILDING_ID = 2
    SLOT = 3


class UpgradeDTO:
    ID = 1
    DEFINITION_ID = 2
    STARTED = 3
    STARTED_AT = 4
    COMPLETED = 5
    COMPLETE_AT = 6


class ValidateBattleLogRequest:
    BATTLE_ID = 1
    LOG = 2
    VALIDATE_AT = 3


class WonderProductionLocationDTO:
    DEFINITION_ID = 1


class WorkerBehaviourDTO:
    AMOUNT = 1
    TYPE = 2
    REQUIRED_WORKERS = 3


class WorkerDTO:
    ID = 1
    TYPE = 2
    LOCATION = 3
    RELEASE_AT = 4


class WorkerLocationDTO:
    TYPE = 1
    ID = 2
    NUMERIC_ID = 3


class WorkerLocationType(IntEnum):
    BUILDING = 0
    EXPANSION = 1
    INCIDENT = 2
    TRADING = 3
    WONDER = 4
    TRADINGHUB = 5


class WorkerType(IntEnum):
    CITY = 0
    TRADING = 1
    PRIEST_MAYA = 2
    SAILOR_VIKINGS = 3
    SEAFARER = 4
    TRADING_VESSEL = 5


class WorkersPush:
    CITY_ID = 1
    WORKERS = 2


class WrappedResponse:
    CONTENT = 1
    ERROR_MESSAGE = 3
    STACK_TRACE = 4
    ERROR_TYPE = 5
    CLIENT_MESSAGE = 6
