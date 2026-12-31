# Operacje klienta 1.153.0

Lista pochodzi z klasy `RequestMapping` w kodzie gry. Obecność adresu nie oznacza, że bot
może go używać. Dozwolone zapisy opisuje [kontrakt](../../contract.md). Każda odpowiedź
ma kopertę `WrappedResponse` i może zawierać dodatkowe wiadomości. Kreska w kolumnie
odpowiedzi oznacza samo potwierdzenie `VoidResponse`.

Adresy z członem `cheat` to narzędzia deweloperskie. Nie wywołuj ich.

## absolution

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/absolution` | `AbsolutionRequest` | `AbsolutionResponse` |

## affront

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/affront/report/alliance-application` | `ReportAllianceApplicationRequest` | `ReportResponseDTO` |
| `/game/affront/report/alliance-application-rejection` | `ReportAllianceApplicationRejectionRequest` | `ReportResponseDTO` |
| `/game/affront/report/alliance-invite` | `ReportAllianceInviteRequest` | `ReportResponseDTO` |
| `/game/affront/report/alliance-invite-rejection` | `ReportAllianceInviteRejectionRequest` | `ReportResponseDTO` |
| `/game/affront/report/alliance-profile` | `ReportAllianceProfileRequest` | `ReportResponseDTO` |
| `/game/affront/report/chat-message` | `ReportChatMessageRequest` | `ReportResponseDTO` |
| `/game/affront/report/player-name` | `ReportPlayerNameRequest` | `ReportResponseDTO` |
| `/game/affront/report/visit-city` | `ReportVisitCityRequest` | `ReportResponseDTO` |

## alliance

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/alliance/city/incident/buy-slot` | `AllianceCityIncidentUnlockSlotRequest` | — |
| `/game/alliance/city/incident/collect` | `AllianceCityIncidentCollectRequest` | — |
| `/game/alliance/city/incident/extend-duration` | `AllianceCityIncidentExtendDurationRequest` | — |
| `/game/alliance/city/incident/join` | `AllianceCityIncidentJoinRequest` | — |
| `/game/alliance/city/incident/skip` | `AllianceCityIncidentSkipRequest` | — |
| `/game/alliance/city/incident/start` | `AllianceCityIncidentStartRequest` | — |
| `/game/alliance/city/production/buy-slot` | `AllianceProductionUnlockSlotRequest` | — |
| `/game/alliance/city/production/collect` | `AllianceProductionCollectRequest` | — |
| `/game/alliance/city/production/join` | `AllianceProductionJoinRequest` | — |
| `/game/alliance/city/production/skip` | `AllianceProductionSkipRequest` | — |
| `/game/alliance/city/quarter/focus` | `AllianceQuarterFocusRequest` | — |
| `/game/alliance/city/quarter/upgrade/buy-slot` | `AllianceQuarterUpgradeUnlockSlotRequest` | — |
| `/game/alliance/city/quarter/upgrade/finish` | `AllianceQuarterUpgradeFinishRequest` | — |
| `/game/alliance/city/quarter/upgrade/join` | `AllianceQuarterUpgradeJoinRequest` | — |
| `/game/alliance/city/quarter/upgrade/pay` | `AllianceQuarterUpgradePayRequest` | — |
| `/game/alliance/city/quarter/upgrade/skip` | `AllianceQuarterUpgradeSkipRequest` | — |
| `/game/alliance/city/technology/focus` | `AllianceTechnologyFocusRequest` | — |
| `/game/alliance/city/technology/pay` | `AllianceTechnologyPayRequest` | — |

## alliances

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/alliances/create` | `AllianceCreateRequest` | — |
| `/game/alliances/hop` | `AllianceHopRequest` | — |
| `/game/alliances/invite/accept` | `AllianceAcceptInvitationRequest` | — |
| `/game/alliances/invite/cancel` | `AllianceCancelInvitationRequest` | — |
| `/game/alliances/invite/reject` | `AllianceRejectInvitationRequest` | — |
| `/game/alliances/invite/send` | `AllianceInviteRequest` | — |
| `/game/alliances/join` | `AllianceJoinRequest` | — |
| `/game/alliances/kick` | `AllianceKickRequest` | — |
| `/game/alliances/leave` | — | — |
| `/game/alliances/members` | `AllianceMembersRequest` | `AllianceMembersResponse` |
| `/game/alliances/request/accept` | `AllianceAcceptApplicationRequest` | — |
| `/game/alliances/request/cancel` | `AllianceCancelApplicationRequest` | — |
| `/game/alliances/request/reject` | `AllianceRejectApplicationRequest` | — |
| `/game/alliances/request/send` | `AllianceApplyApplicationRequest` | — |
| `/game/alliances/role` | `AllianceChangeRoleRequest` | — |
| `/game/alliances/search` | `SearchAllianceRequest` | `SearchAllianceResponse` |
| `/game/alliances/search/suggest/alliance` | — | `SearchAllianceResponse` |
| `/game/alliances/settings` | `AllianceChangeSettingsRequest` | — |

## battle

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/battle/complete-wave` | `CompleteBattleWaveRequest` | — |
| `/game/battle/finish` | `FinishBattleRequest` | — |
| `/game/battle/heal-units` | `HealUnitsRequest` | — |
| `/game/battle/start` | `StartBattleRequest` | — |
| `/game/battle/start-next-wave` | `StartNextBattleWaveRequest` | — |
| `/game/battle/validate` | `ValidateBattleLogRequest` | — |

## bazaar

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/bazaar/buy-offer` | `BuyOfferRequest` | — |
| `/game/bazaar/generate-offers` | `GenerateOffersRequest` | — |
| `/game/bazaar/unlock-premium-slot` | `UnlockPremiumOfferSlotRequest` | — |

## board-game-event

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/board-game-event/collect-milestone` | `CollectBoardGameMilestoneRequest` | `BoardGameEventDTO` |
| `/game/board-game-event/roll-dice` | `RollDiceRequestDTO` | `RollDiceResponse` |
| `/game/board-game-event/upgrade-field` | `UpgradeBoarGameFieldRequest` | `BoardGameEventDTO` |

## building

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/building/apply-customization` | `ApplyCustomizationRequest` | — |
| `/game/building/finish-construction` | `FinishConstructionRequest` | `BuildingDTO` |
| `/game/building/finish-upgrade` | `FinishUpgradeRequest` | `BuildingDTO` |
| `/game/building/multi-move` | `MultiMoveBuildingRequest` | — |
| `/game/building/sell` | `SellBuildingRequest` | — |
| `/game/building/skip-construction` | `SkipConstructionRequest` | `BuildingDTO` |
| `/game/building/skip-upgrade` | `SkipUpgradeRequest` | `BuildingDTO` |
| `/game/building/start-construction` | `StartConstructionRequest` | `StartConstructionResponse` |
| `/game/building/start-upgrade` | `StartUpgradeRequest` | `BuildingDTO` |
| `/game/building/sync` | `SyncBuildingRequest` | — |
| `/game/building/unlock-slot` | `UnlockNextProductionSlotRequest` | — |

## campaign

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/campaign` | — | `CampaignStateDTO` |
| `/game/campaign/acquire-region` | `AcquireRegionRequest` | `RegionDTO` |
| `/game/campaign/discover-region` | `DiscoverRegionRequest` | `RegionDTO` |
| `/game/campaign/scout-region` | `ScoutRegionRequest` | `RegionDTO` |
| `/game/campaign/skip-scouting` | `SkipScoutingRequest` | — |
| `/game/campaign/sync` | `SyncRegionRequest` | — |

## cheat

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/dev/cheat` | `CheatDTO` | — |
| `/dev/cheat/startup` | `StartupCheatRequest` | `StartupResponse` |
| `/game/cheat` | `CheatDTO` | — |
| `/game/cheat/startup` | `StartupCheatRequest` | `StartupResponse` |

## chest-event

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/chest-event/open-chest` | `OpenChestEventChestRequest` | `ChestEventDTO` |

## city

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/city` | `GetCityRequest` | `CityDTO` |
| `/game/city/finish-unlock-area` | `FinishUnlockAreaRequest` | `GridAreaDTO` |
| `/game/city/partial-pay-area` | `PartialPayAreaRequest` | `GridAreaDTO` |
| `/game/city/prepare-grant-worker` | `PrepareGrantWorkerRequest` | — |
| `/game/city/skip-unlock-area` | `SkipUnlockAreaRequest` | `GridAreaDTO` |
| `/game/city/sync-unlock-area` | `SyncUnlockAreaRequest` | — |
| `/game/city/unlock-area` | `UnlockAreaRequest` | `GridAreaDTO` |

## commander

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/commander/save-deck` | `SaveCommanderDeckRequestDTO` | — |

## customization

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/customization/complete-collection` | `CollectCustomizationCollectionRequest` | — |
| `/game/customization/set-display-mode` | `SetDisplayModeRequest` | — |

## daily-bonus

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/daily-bonus/collect` | `DailyBonusCollectRequest` | `DailyBonusPush` |
| `/game/daily-bonus/purchase-progress` | `DailyBonusPurchaseProgressRequest` | `DailyBonusPush` |

## event

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/event/buy-offer` | `BuyEventShopOfferRequest` | — |
| `/game/event/get` | `GetEventRequest` | — |
| `/game/event/mark-tutorial-as-seen` | `MarkEventTutorialAsSeenRequest` | — |

## event-daily-login

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/event-daily-login/claim` | `ClaimDailyLoginRequest` | — |

## event-ranking

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/event-ranking/get` | `GetPlayerEventRankingRequest` | `PlayerEventRankingUpdatedDTO` |

## featureflags

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/featureflags` (GET) | — | `FeatureFlagsResponse` |

## friend-referral

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/friend-referral/claim-milestone` | `ClaimFriendReferralMilestoneRequest` | — |

## friends

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/friends/accept` | `FriendRequest` | `FriendsDTO` |
| `/game/friends/delete` | `FriendRequest` | `FriendsDTO` |
| `/game/friends/find` | `FindFriendRequest` | `FindFriendResultDTO` |
| `/game/friends/get-all` | — | `FriendsDTO` |
| `/game/friends/invite` | `FriendRequest` | `FriendRequestDTO` |
| `/game/friends/toggle-receiving-invitation` | `ReceivingInvitationRequest` | — |

## gamedesign

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/gamedesign` | `GameDesignRequest` | `GameDesignResponse` |

## heritage-vault

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/heritage-vault/accept-keeper-offer` | `AcceptKeeperOfferRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/cancel-conversion` | `CancelHeritageConversionRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/change-appearance` | `ChangeHeritageAppearanceRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/donate-building` | `DonateHeritageBuildingRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/donate-resource` | `DonateHeritageResourceRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/keeper-offers` | `GetKeeperOffersRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/keeper-ranking` | `GetKeeperRankingRequest` | `KeeperRankingDTO` |
| `/game/heritage-vault/skip-conversion` | `SkipHeritageConversionRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/skip-cooldown` | `SkipHeritageCooldownRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/start-conversion` | `StartHeritageConversionRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/switch-effect` | `SwitchHeritageEffectRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/sync-conversions` | `SyncHeritageConversionsRequest` | `HeritageVaultThemeDTO` |
| `/game/heritage-vault/unlock-slot` | `UnlockHeritageSlotRequest` | `HeritageVaultThemeDTO` |

## incident

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/incident/city` | `GetCityIncidentsRequest` | `CityIncidentsDTO` |
| `/game/incident/collect` | `CollectIncidentRequest` | `CityIncidentsDTO` |
| `/game/incident/seen` | `MarkIncidentAsSeenRequest` | — |
| `/game/incident/skip` | `SkipIncidentRequest` | — |
| `/game/incident/solve` | `SolveIncidentRequest` | — |
| `/game/incident/spawn` | `SpawnIncidentInCityRequest` | `CityIncidentsDTO` |
| `/game/incident/sync` | `SyncIncidentRequest` | — |

## inventory

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/inventory/sync-resources` | `SyncResourcesRequest` | `InventoryDTO` |
| `/game/inventory/use-item` | `UseItemRequest` | — |

## loca

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/loca` | `LocaRequest` | `LocaResponse` |

## merge-event

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/merge-event/batch-request` | `MergeEventBatchRequest` | — |
| `/game/merge-event/cancel-order` | `CancelMergeEventOrderRequest` | `MergeEventDTO` |
| `/game/merge-event/complete-order` | `CompleteMergeEventOrderRequest` | `MergeEventDTO` |
| `/game/merge-event/move-item` | `MoveItemRequestDTO` | `MergeItemDTO` |
| `/game/merge-event/skip-order` | `SkipMergeEventOrderRequest` | `MergeEventDTO` |
| `/game/merge-event/spawn-item` | `SpawnItemRequestDTO` | — |
| `/game/merge-event/use-joker` | `UseJokerRequestDTO` | `MergeEventDTO` |

## negotiation-game

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/negotiation-game/buy-turn` | `BuyNegotiationGameTurnRequest` | — |
| `/game/negotiation-game/cancel` | `CancelNegotiationGameRequest` | — |
| `/game/negotiation-game/start` | `NegotiationGameStartRequest` | `NegotiationGameDTO` |
| `/game/negotiation-game/turn` | `SubmitNegotiationGameTurnRequest` | `NegotiationGameDTO` |

## notification-center

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/notification-center/delete` | `NotificationCenterDeleteRequest` | — |

## piggy-bank

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/piggy-bank/validate-buy` | `PiggyBankValidateBuyRequest` | — |

## player

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/player/display-name` | `ChangeDisplayNameRequest` | `ChangeDisplayNameResponse` |
| `/game/player/idfv` | `UpdateIdfvRequest` | — |
| `/game/player/locale` | `ChangeLocaleRequest` | — |
| `/game/player/player-profile` | `GetPlayerProfileRequest` | `PlayerProfileDTO` |
| `/game/player/portrait-id` | `ChangePortraitIdRequest` | — |
| `/game/player/receive-invitations` | `ChangeReceiveInviteRequest` | — |
| `/game/player/resend-email-confirmation-mail` | — | `ResendEmailConfirmationMailResponse` |
| `/game/player/send-sso-mail` | `SendSSOEmailRequest` | `SendSSOEmailResponse` |
| `/game/player/toggle-ath-opt-out` | `ToggleAthOptOutRequest` | — |

## player-encounters

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/player-encounters/buy-arsenal-offer` | `BuyArsenalShopOfferRequest` | — |
| `/game/player-encounters/buy-attempts-with-premium` | `BuyPlayerEncounterAttemptsWithPremiumRequest` | — |
| `/game/player-encounters/enter-encounter` | — | — |
| `/game/player-encounters/find-opponents` | — | `PlayerEncountersMatchmakingResultsDTO` |
| `/game/player-encounters/find-ranking-thresholds` | — | `PlayerEncountersRankingThresholdsDTO` |
| `/game/player-encounters/get-battle-logs` | `GetBattleLogsRequest` | `PlayerEncountersBattlesDTO` |
| `/game/player-encounters/get-ranking` | `GetLeagueRankingRequest` | `LeagueRankingDTO` |
| `/game/player-encounters/reshuffle-opponents` | `PlayerEncountersReshuffleOpponentsRequest` | `PlayerEncountersMatchmakingResultsDTO` |
| `/game/player-encounters/trigger-ended-seasons` | — | — |
| `/game/player-encounters/update-defense` | `PlayerEncountersUpdateDefenseRequest` | `PlayerEncountersDefenseDTO` |

## portraits

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/portraits/buy-frame` | `BuyFrameRequest` | — |
| `/game/portraits/buy-portrait` | `BuyPortraitRequest` | — |
| `/game/portraits/frame-id` | `ChangeFrameRequest` | — |
| `/game/portraits/portrait-id` | `ChangePortraitRequest` | — |

## production

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/production/cancel` | `ProductionCancelRequest` | — |
| `/game/production/collect-any-production` | `ProductionCollectRequest` | — |
| `/game/production/collect-worker-production` | `ProductionCollectWorkerRequest` | — |
| `/game/production/queue` | `ProductionQueueMultipleRequest` | — |
| `/game/production/skip` | `ProductionSkipRequest` | — |
| `/game/production/skip-all` | `ProductionSkipAllRequest` | — |
| `/game/production/sync` | `ProductionSyncRequest` | — |
| `/game/production/unlock-slot` | `UnlockNextProductionSlotRequestNew` | — |

## push

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/push/register` | `PushNotificationRegistrationRequest` | — |

## questline

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/questline/accept` | `AcceptQuestRequest` | — |
| `/game/questline/complete` | `CompleteQuestRequest` | `QuestlinesDTO` |
| `/game/questline/partial-pay` | `PartialPayQuestRequest` | — |
| `/game/questline/partial-pay-unit` | `PartialPayUnitQuestRequest` | — |

## ranking

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/ranking/alliance` | `GetAllianceRankingRequest` | `AllianceRanksDTO` |
| `/game/ranking/player` | `GetRankingRequest` | `PlayerRanksDTO` |

## resources

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/resources/buy` | `BuyResourcesRequest` | — |

## season-pass

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/season-pass/buy-progress` | `BuyProgressRequest` | — |
| `/game/season-pass/claim-progress` | `ClaimProgressRequest` | — |

## selectionkit

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/selectionkit/open` | `SelectionKitOpenRequest` | — |

## shop

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/shop/get-shop` | `GetShopRequest` | `ShopDTO` |
| `/game/shop/purchase-displayed` | `ShopPurchaseDisplayedRequest` | — |

## skin

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/skin/apply` | `ApplySkinRequest` | — |
| `/game/skin/remove` | `RemoveSkinRequest` | — |

## socketserver

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/socketserver` (GET) | — | `SocketLoginResponse` |

## startup

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/startup` | — | `StartupResponse` |

## status-indicator

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/status-indicator/mark-all-as-seen` | — | — |
| `/game/status-indicator/mark-as-seen` | `PlayerStatusIndicatorMarkAsSeenRequest` | — |
| `/game/status-indicator/mark-as-seen-batch` | `PlayerStatusIndicatorMarkAsSeenBatchRequest` | — |

## taskpool

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/taskpool/collect` | `CollectTaskRequest` | — |
| `/game/taskpool/partial-pay` | `PartialPayQuestRequest` | — |
| `/game/taskpool/partial-pay-unit` | `PartialPayUnitQuestRequest` | — |

## technology

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/technology/invest-on-technology` | `InvestOnTechnologyRequest` | — |
| `/game/technology/unlock-technology` | `UnlockTechnologyRequest` | — |

## text-validation

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/text-validation` | `TextValidationsRequestDTO` | `TextValidationsResponseDTO` |

## tracking

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/tracking/send` | `TrackingEventDTO` | — |
| `/game/tracking/snippet` | `TrackingSnippetRequest` | `TrackingSnippetResponse` |

## trading

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/trading/accept-offer` | `AcceptTradeOfferRequest` | — |
| `/game/trading/collect-accepted-offer` | `CollectAcceptedTradeOfferRequest` | — |
| `/game/trading/create-offer` | `CreateOfferRequest` | — |
| `/game/trading/delete-offer` | `DeleteTradeOfferRequest` | — |
| `/game/trading/global-offers` | `GetGlobalTradeOffersRequest` | `GlobalTradeOffersDTO` |
| `/game/trading/share-trade-offer` | `ShareTradeOfferRequest` | — |
| `/game/trading/skip-cooldown` | `SkipCooldownRequest` | — |
| `/game/trading/slots` | `GetSlotsRequest` | `TradeOfferSlotsDTO` |
| `/game/trading/trade-partners` | `GetTradePartnersRequest` | `TradePartnerDetailsDTO` |
| `/game/trading/unlock-premium-slot` | `UnlockPremiumTradeSlotRequest` | — |

## trading-culture

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/trading-culture/finish-unlocking-expansion` | `FinishUnlockingTradingExpansionRequest` | `TradingCultureExpansionDTO` |
| `/game/trading-culture/start-unlocking-expansion` | `StartUnlockingTradingExpansionRequest` | `TradingCultureExpansionDTO` |

## trading-culture-hub

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/trading-culture-hub/enhancements/cancel-construction` | `CancelEnhancementConstructionRequest` | — |
| `/game/trading-culture-hub/enhancements/finish-construction` | `FinishEnhancementConstructionRequest` | `TradingCultureHubEnhancementDTO` |
| `/game/trading-culture-hub/enhancements/skip-construction` | `SkipEnhancementConstructionRequest` | `TradingCultureHubEnhancementDTO` |
| `/game/trading-culture-hub/enhancements/start-construction` | `StartEnhancementConstructionRequest` | `TradingCultureHubEnhancementDTO` |
| `/game/trading-culture-hub/enhancements/tear-down` | `TearDownEnhancementRequest` | — |
| `/game/trading-culture-hub/finish-unlocking` | `FinishUnlockingTradingHubUnlockRequest` | `TradingCultureHubDTO` |
| `/game/trading-culture-hub/finish-upgrade` | `FinishHubUpgradeRequest` | `TradingCultureHubDTO` |
| `/game/trading-culture-hub/partial-pay` | `PartialPayTradingHubUnlockRequest` | `TradingCultureHubDTO` |
| `/game/trading-culture-hub/skip-unlock` | `SkipHubUnlockRequest` | `TradingCultureHubDTO` |
| `/game/trading-culture-hub/skip-upgrade` | `SkipHubUpgradeRequest` | `TradingCultureHubDTO` |
| `/game/trading-culture-hub/start-upgrade` | `StartHubUpgradeRequest` | `TradingCultureHubDTO` |

## treasure-hunt

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/treasure-hunt/buy-attempt-with-resource` | `BuyAttemptsWithResourceRequest` | — |
| `/game/treasure-hunt/buy-attempts-with-premium` | `BuyAttemptsWithPremiumRequest` | — |
| `/game/treasure-hunt/donate-attempts` | `DonateTreasureHuntAttemptsRequest` | — |
| `/game/treasure-hunt/donations` | — | `TreasureHuntDonationsDTO` |
| `/game/treasure-hunt/group-ranking` | — | `TreasureHuntGroupRankingsDTO` |
| `/game/treasure-hunt/increase-difficulty` | `IncreaseTreasureHuntDifficultyRequest` | — |
| `/game/treasure-hunt/open-checkpoint-chest` | `OpenTreasureHuntCheckpointChestRequest` | — |
| `/game/treasure-hunt/open-chest` | `OpenTreasureHuntChestRequest` | — |
| `/game/treasure-hunt/open-group-ranking-chest` | `OpenTreasureHuntGroupRankingChestRequest` | — |
| `/game/treasure-hunt/ranking` | — | `TreasureHuntRankingDTO` |

## tutorial

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/tutorial/finish` | `FinishTutorialRequest` | — |
| `/game/tutorial/reset` | `ResetTutorialRequest` | — |

## unit

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/unit/sync` | — | — |

## video-rewards

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/video-rewards/available` | — | `VideoLoadedResponse` |
| `/game/video-rewards/dismiss` | `VideoDismissRequest` | `VideoDismissResponse` |
| `/game/video-rewards/failed` | `FailedWatchingVideoRequest` | — |
| `/game/video-rewards/see` | `SeeVideoAvailableRequest` | — |
| `/game/video-rewards/start-watch` | `StartWatchingVideoRequest` | — |
| `/game/video-rewards/watched` | `VideoWatchedRequest` | `VideoWatchedResponse` |

## visit-city

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/visit-city` | `VisitCityRequest` | `OtherCityDTO` |

## voucher

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/voucher/redeem` | `RedeemVoucherRequest` | — |

## wakeup

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/wakeup` | — | — |

## wonder

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/wonder/buy-chest` | `BuyChestRequest` | — |
| `/game/wonder/cancel-contribution-request` | `CancelContributionRequest` | — |
| `/game/wonder/contribute` | `ContributeRequest` | — |
| `/game/wonder/create-contribution-request` | `CreateContributionRequest` | — |
| `/game/wonder/filter-contributions` | `GetFilteredContributionsRequest` | `WonderContributionsDTO` |
| `/game/wonder/finish-upgrade` | `FinishWonderUpgradeRequest` | `ReworkedWonderDTO` |
| `/game/wonder/get-contributions` | `GetContributionsRequest` | `WonderContributionsDTO` |
| `/game/wonder/set-favorite` | `SetFavoriteWonderRequest` | — |
| `/game/wonder/set-wonder-activity` | `SetWonderActivityRequest` | — |
| `/game/wonder/skip-upgrade` | `SkipWonderUpgradeRequest` | `ReworkedWonderDTO` |
| `/game/wonder/start-upgrade` | `StartWonderUpgradeRequest` | `ReworkedWonderDTO` |
| `/game/wonder/swap-wonders` | `SwapWondersRequest` | — |
| `/game/wonder/sync` | `SyncWonderRequest` | — |

## wonder-layout

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/wonder-layout/activate-layout` | `ActivateLayoutRequest` | — |
| `/game/wonder-layout/buy-layout` | `BuyLayoutRequest` | — |
| `/game/wonder-layout/change-layout-name` | `ChangeLayoutNameRequest` | — |
| `/game/wonder-layout/save-layout` | `SaveLayoutRequest` | — |

## world

| Adres | Żądanie | Odpowiedź |
|---|---|---|
| `/game/world/get-worlds` | — | `GetWorldsResponse` |
