# Kontrakt EU w RoCBot 0.6.1

## Co zostało sprawdzone

Źródłami są lokalne nagrania HAR przeglądarki z klientem 1.153.0, pomocniczy roc_stan.py oraz kod [RoC City Planner](https://github.com/bbqhax42/roc-city-planner). W dostępnych materiałach wydawcy i projektach społecznościowych nie znaleziono kompletnej oficjalnej specyfikacji API, SDK, REST, SOAP ani plików .proto dla tych operacji. Samo występowanie adresu w HAR nie wystarcza do jego włączenia. [Pomoc wydawcy o farmach](https://support.innogames.com/kb/RiseofCultures/en_DK/1028/What-do-the-farms-do) opisuje mechanikę, a nie kontrakt sieciowy.

Pierwsze nagranie pozwoliło sprawdzić dekodowanie stolicy, pola trzech odbiorów i trzech uzupełnień kolejek oraz odczyt dwóch odpowiedzi handlowych. Dwa pliki z poprzedniego etapu mają te same 48 wpisów pod `/game/`. Pokazują odbiór monet i trzy osobne zlecenia tej samej receptury na farmie domowej po 7200 s każde. Nie zaobserwowano wyboru 2 ani 10 minut na farmie wiejskiej.

Kolejność identyfikatorów w powtarzanych polach lokalizacji i pracowników może być inna. Porównanie sprawdza ich zestaw z licznością. W teście HAR kolejne stany powstają przez zastosowanie zmian z odpowiedzi. Jest tylko jedna odpowiedź startup. Niezależne potwierdzenie kolejnym startup, ponowne logowanie i błędy transportu przetestowano na danych syntetycznych przez HTTPX MockTransport. Nie zalogowano się do gry podczas prac.

## Nagranie z 31 grudnia 2026, godz. 08:34

W `nowe2.har` jest jeden startup. Odtworzono 40 budynków, 28 wpisów produkcji, 3 wolnych pracowników miejskich i 14 zajętych. Pięć osób miało przydział typu 4 do cudu świata. Cztery osoby z grupy handlowej nie wchodzą do 17 pracowników miasta.

- Potwierdzono odebranie ulepszenia farmy wiejskiej z poziomu 6 na 7, ukończenie ulepszenia Stonehenge i odbiór jednego punktu badań. Zebrano też 23 596 monet, 11 200 żywności i dwa razy po 31 bransolet. Dodatkowe zlecenia rzemieślnika i kamieniarza wiązały się z wydatkami.
- Piechota minojska miała już 2 osoby w jednym oddziale. W kolejce pojawiły się 12 i 10 za 3484 monety i 2017 żywności, z obsadą 3 i czasem 300 s na wpis. Łucznicy mieli 8 i 7 w oddziałach. Serwer przyjął jedną jednostkę za 225 monet i 135 żywności, 2 pracowników na 300 s. Odbiór dał przyrost 1 i nową liczebność 8. Kawaleria miała dwa zlecenia po 4 jednostki, 2 pracowników na 600 s na wpis i łączny koszt 5400 monet i 3240 żywności.
- Dwie operacje `trading/create-offer` dotyczyły każda 20 szt. iron_pendant. Powiązano pozycję, towar, ilość i identyfikator z potwierdzeniem, listą zaakceptowanych ofert i odebraniem po 300 żetonów. Cena w tym nagraniu wynika ze zmiany salda po odbiorze. Brakuje wiążącej wyceny przed wystawieniem.
- Czas z DailyBonusPush odpowiada 30 grudnia 14:03:12 w Polsce. Przy wskazanym przez użytkownika okresie 24 h termin prognozowany wypada 31 grudnia o 14:03:12. W pliku nie ma `daily-bonus/collect`.

## Nagranie z 30 grudnia 2026, godz. 18:25

Lokalne `nowe.har` ma 152 wpisy gry, jeden startup, 40 budynków, 27 wpisów produkcji i 17 pracowników miejskich. Raport `rocbot.har` odtwarza zmiany w kolejności odpowiedzi. Porównanie ze świeżym startup po zapisie sprawdzono syntetycznie. Koszty w tabeli dotyczą całej pary zleceń, a czas dotyczy jednej pozycji.

| Koszary | Poziom | Obsada całej kolejki | Czas jednej pozycji | Monety | Żywność | Odebrane jednostki |
|---|---:|---:|---:|---:|---:|---:|
| Piechota, epoka brązu | 2 | 2 | 120 s | 1800 | 1000 | 24 |
| Kawaleria, epoka brązu | 2 | 2 | 600 s | 5400 | 3240 | 8 w dwóch odbiorach |
| Piechota, epoka minojska | 3 | 3 | 300 s | 3800 | 2200 | 24 |

- Cztery odbiory monet z domów zwiększyły saldo łącznie o 42 707. Inne odbiory to 5800 żywności, 31 bransolet i 31 wisiorków.
- Własna oferta obejmowała 20 szt. iron_pendant. Odbiór dał 300 żetonów handlowych. Zakup z oferty globalnej dodał 100 szt. marble_bust i odjął 1500 żetonów. W obu przypadkach identyfikator z listy pasował do operacji i potwierdzenia. Cena jednostkowa 15 wynika z różnicy sald w tej próbce.
- Trzy żądania production/cancel dla tej samej farmy kolejno usunęły pierwszy wpis. Ostatnie zwolniło pracowników. Brak osobnego formatu anulowania wszystkich pozycji w jednym żądaniu.
- Cztery etapy bitwy miały ten sam identyfikator. Przegrana jest znana z relacji użytkownika. Odpowiedzi zawierały jedynie VoidResponse.
- Ulepszenie drugiego budynku piechoty trwało już przy startup. Po building/sync pracownicy byli wolni. Po building/finish-upgrade nazwa odpowiadała epoce minojskiej, a poziom wzrósł z 2 do 3. Późniejsze production/queue dotyczyło szkolenia. Brak polecenia rozpoczęcia budowy.
- Przy incydencie ze skrzynią pojawiły się kolejno spawn, seen, solve, sync i collect. Cztery identyfikatory pracowników z solve odpowiadały nowym przydziałom w WorkersPush. Po 120 s w sync te same osoby były wolne. Po kolejnych 11 s collect usunął incydent z listy i saldo punktów badań wzrosło z 1 do 4. Pole 6 incydentu w tej próbce odpowiada chwili pojawienia się. Nie wyznaczamy z niego terminu zniknięcia.

## Połączenie i sesja

1. [client.py](https://github.com/bbqhax42/roc-city-planner/blob/main/client.py) i [planner.py](https://github.com/bbqhax42/roc-city-planner/blob/main/planner.py) opisują logowanie przez portal eu-play. Każde konto używa odrębnego AsyncClient, hasła z Docker Secrets i cookies w pamięci. Serwis sprawdza HTTPS i każde przekierowanie do eu0. Login portalowy z hasłem nie występuje w dostarczonym nagraniu.
2. POST JSON do `/core/api/account/play` na eu0 z BROWSER_SESSION i pustym wyborem świata. Odpowiedź wskazuje dynamiczny URL i worldId. Sprawdzane są domena gry, HTTPS, brak jawnego portu, zgodność świata z ACC.ini i identyfikator sesji. W nagraniu świat 2 wskazał eu2. Kod nie ustawia tego świata na stałe.
3. POST protobuf do wybranego serwera. Wersja pochodzi ze strony klienta, każde żądanie ma nowy UUID. Odczyty mają limit wielkości i pojedyncze ponowienie po przekroczeniu czasu. Zapisy nie są ponawiane. HTTP 429 i 5xx uwzględniają Retry-After wyrażony w sekundach lub datą HTTP.
4. HTTP 202 z polem 5 równym 555876709 na obsługiwanym odczycie wskazuje możliwy konflikt sesji. Tak samo jak przy HTTP 401 bot odrzuca sesję i przy dodatnim `wznowienie_sesji_po` planuje nową próbę. Domyślnie czeka 1800 s, z uwzględnieniem minimalnego odstępu i godzinowego limitu logowań. Zero wymaga ręcznego wznowienia. Starsze pauzy sesji są przeliczane względem czasu zdarzenia. CAPTCHA, dodatkowa weryfikacja i blokada nadal zatrzymują konto. Wznowienie nie powtarza wysłanych zleceń.
5. Przy każdym logowaniu i w każdym cyklu używany jest `/game/startup` z pustym ciałem. Jeśli odpowiedź nie zawiera wybranego miasta, dostawca odczytowy korzysta z `/game/city` z Timestamp w polu 2 i identyfikatorem w 3. Odczytujemy wtedy dane konta z bieżącego startup i dane miasta z osobnej odpowiedzi. Brak wpisów produkcji w takiej odpowiedzi pozostaje nieznany. Taki odczyt nie uprawnia do zapisu. Brak danych nie jest podstawą do tworzenia ofert.
6. Przy każdym logowaniu pobieramy `/game/gamedesign` z polem 1 równym invalid według przykładu z plannera. Katalog dotyczy bieżącej sesji i jest niezależny od listy włączonych modułów. W HAR jest tylko odpowiedź referencyjna bez katalogu budynków. Brak definicji wyłącza rekomendacje. W wersji 1.153.0 odczyt `/game/trading/slots` z Timestamp w polu 1 odbywa się po zalogowaniu, a przy włączonym module handlu również w kolejnych cyklach. TradeOfferSlotsDTO podaje listę w 1 i sumę w 2. Liczbę wolnych miejsc określamy wyłącznie przy spójnych numerach pozycji i jawnie pustym polu 2.

## Co odczytuje dekoder

[Format protobuf](https://protobuf.dev/programming-guides/encoding/) i [pb.py](https://github.com/bbqhax42/roc-city-planner/blob/main/pb.py) opisują kodowanie. Czytnik kontroluje zakresy, długości, typy wire i liczność pól. Koperta ma powtarzane pole 1 z Any zawierającym typ w 1 i dane w 2. Nie wykonujemy wyrażeń z gry i nie ładujemy pickle.

| Wiadomość | Użyte pola i ograniczenia |
|---|---|
| CityDTO | Typ w 3 lub 2, budynki 4, pracownicy 5, ekspansje 6. W ekspansji pozycja 2 i 3, wymiary 6 i 7. Pole 5 wyklucza grunt w budowie |
| BuildingDTO | Identyfikator 1/1/1, nazwa 2, pozycja 4 i 5, wpisy 6, obrót 9, rozmiar kolejki 11, skórka 15, poziom 18, zmiany kultury ze znakiem 21/2 |
| Wpis produkcji | Numer 1, receptura 2, czas 3, pozycja 6, znacznik ukończenia 7, liczba szkolonych jednostek 10 i długość w sekundach 14. Pusty czas oznacza nieznany start. Koniec to start zaokrąglony w górę plus długość. Prognoza zwolnienia pracownika uwzględnia kolejne pozycje i nie przydziela go wcześniej |
| Pracownicy | Identyfikator w 1, rodzaj w 2, powiązanie z budynkiem 3/2. Po odblokowaniu handlu WorkersPush zawiera dodatkowe wpisy z polem 2 równym 1. Dekoder oddziela tę grupę od załogi miasta. Pracownik miasta z samym identyfikatorem lub jawnie zerowym typem jest wolny. Nierozpoznany typ lub przydział blokuje planowanie zależne od pracowników. Pracownik typu 0 z przydziałem o polach 1 równym 2 oraz 3 z numerem incydentu pozostaje zajęty. Przydział typu 4 z odwołaniem w 2 oznacza zajęcie przy cudzie świata. Przydziały pochodzą z CityDTO. Po starcie pustej farmy dodatkowo sprawdzana jest pełna lista przydziałów miejskich w WorkersPush. Identyfikatory pracowników pozostają w pamięci |
| InventoryDTO, InventoryUpdateDTO | Wpisy 1, definicja Any w 1, nazwa ResourceDefinitionDTO w 1, saldo bezwzględne w 2. Odczyt obejmuje food, coins, premium, research_points, towary i inne zasoby. Pominięta liczba pozostaje nieznana. Wyraźne zero jest zapisywane |
| PlayerDTO, ResearchStateDTO | Epoka 6. W wierszach badań 1 identyfikator 2, kod stanu 3 i wkłady 4. Stan 2 jest używany tylko przez lokalny filtr wymagań |
| QuestlinesDTO i DailyBonusPush | Wiersze 1, nazwa 2, stan 3, wartości zadań 5. W bonusie indeks 1/3 i czas 1/4 nie wystarczają do potwierdzenia odbioru |
| PlayerIncidentsDTO, CityIncidentsDTO | Lista miast w polu 1 gracza lub osobne wiadomości miast. Odczytujemy typ miasta w 1 i listę incydentów w 2. Każdy incydent musi wskazywać typ w 2 i to samo miasto w 3. Pomijamy dane sojuszu. Brak jednoznacznego miasta daje brak danych |
| CampaignStateDTO, UnitSquadDTO, CommandersDTO | Kody stanów regionów, suma pól 2 dla wszystkich wpisów danego typu, odciski oddziałów z ich przydziałami, identyfikatory dowódców. Pole oddziału nie jest interpretowane jako stan całej armii |
| AllianceCityDTO, AllianceProductionDTO | Typ miasta i nazwy produkcji w polu 2. Bez oceny kosztów wkładu |
| ChestEventDTO, SeasonPassEventDTO, TreasureHuntDTO, PlayerEncountersSeasonDTO | Nazwy i czasy końca wydarzeń, znaczniki czasu 5/6 oraz 3/4 odpowiednio dla skarbów i sezonów. Służą do planowania odczytu |
| BuildingDefinitionDTO | Wymiary 3 i 4, komponenty 5 i progi 11. Dla statycznego CultureComponentDTO zasięg 2 i emisja 3. Nieznane modyfikatory wyłączają szacowanie emisji |

Dane niepełne są zachowywane w historii ze znacznikiem stale. Reguły otrzymują tylko aktualną odpowiedź. Brak kolejki przy odczycie częściowym to null, pełny odczyt bez wpisów daje pustą listę. W SQLite szczegóły wszystkich pozycji są w snapshot, tabela production zawiera wyłącznie pozycje ze znanym końcem.

## Dobór produkcji

Z bieżącego BuildingDefinitionDTO pobieramy poziom 12 i komponenty 5. ProductionComponentDTO musi wskazywać tę samą nazwę budynku, zgodne czasy 5/1 i 6/1, a w WorkerBehaviourDTO z pola 14 zgodne liczby 3/1 oraz 3/4/1. Wariant farmy wymaga rodzaju 1, braku kosztów w 8 i wyjścia food w 15/2. Prognozę liczymy z bazowej ilości i premii wyznaczonej na podstawie progów kultury. Katalog poziomu 6 z JSONL potwierdza czasy 120, 600, 3600 s dla wiejskiej i 7200, 14400, 21600 s dla domowej. Parametry pobieramy na nowo po każdym logowaniu. Aktualny poziom, obsadę, liczbę odblokowanych miejsc, stan kolejki i salda sprawdzamy przy każdym startup.

Dla koszar rodzaj 3 i pole 10/2 określają liczebność pełnego oddziału. Pozycje i stan odczytujemy z UnitSquadDTO osobno dla każdego budynku. Dla kosztu pełnego oddziału przyjmujemy tylko dwa ujemne składniki z 8, coins i food, zakodowane jako 64-bitowe liczby ze znakiem. Eksport 0.5.0 zastąpił kwoty tekstem. Ten odczyt cen sprawdzono syntetycznie, wymaga porównania z bieżącym katalogiem na VPS. Przy uzupełnieniu częściowym prognoza kosztu każdej pozycji jest zaokrąglana w górę. Kolejka z brakującymi danymi nie otrzyma zlecenia.

## Dopuszczone zapisy

Wymagany jest dostawca eu_potwierdzone, tryb wykonanie, właściwy moduł, stolica i dokładna wersja 1.153.0. Konieczne są aktualne salda food, coins i premium. Nie ma możliwości wskazania własnego URL ani przesłania dowolnego protobuf przez konfigurację.

| Operacja | Warunek, format i dowód |
|---|---|
| POST `/game/production/collect-any-production` | Powtarzane lokalizacje BuildingProductionLocationDTO w 1, Timestamp w 2, znacznik 1 w 3 i nazwa zasobu w 4. Dla monet z dwóch zaobserwowanych typów domów wymagany odstęp od początku naliczania. Dla farm i rzemieślnika wymagane są jednocześnie znacznik ukończenia oraz upływ czasu. Sprawdzane są VoidResponse, dokładny zestaw BuildingDTO, zniknięcie odebranych wpisów lub reset zegara monet i wzrost salda w InventoryUpdateDTO |
| POST `/game/production/queue` — start farmy | Wymaga `start_pustych_farm = TAK`, pustej kolejki bez przydziałów i skórki, wolnego miejsca, zgodnej definicji Rural lub Domestic i wolnej obsady ponad rezerwę. Bez katalogu możliwy jest tylko wcześniejszy wariant Domestic z czynnym wzorcem tego samego typu i poziomu. Weryfikujemy pełny WorkersPush i nowy wpis BuildingDTO |
| POST `/game/production/queue` — uzupełnienie | Wymagamy trwającej jednorodnej kolejki, zgodnego czasu, tej samej obsady i miejsca. Bez katalogu nadal działa wariant Domestic 1→2 oraz Domestic i Rural 2→3. Weryfikujemy zachowanie wcześniejszych wpisów i pozycję nowego |
| POST `/game/production/queue` — koszary | `start_pustych_koszar = TAK`, moduł i priorytety szkolenia, wolna obsada, limity, rezerwy i cena. Wykonanie tylko dla pełnych oddziałów w pustych koszarach piechoty z brązu lub minojskiej i kawalerii z brązu. Wpisy w 2 zawierają tę samą obsadę. Weryfikujemy stan pracowników, liczbę wpisów, ilości, czasy i dokładną zmianę sald. Łucznicy i częściowe uzupełnienia tylko w symulacji |
| POST `/game/production/collect-any-production` — Stonehenge | `odbieraj_cud_świata = TAK` i moduł zbierania. Wymagane gotowe zlecenie w ReworkedWonderDTO, lokalizacja WonderProductionLocationDTO i research_points. Odpowiedź musi wykazać reset czasu, ten sam wpis, wzrost salda i brak innych zmian magazynu. Osobny startup potwierdza wpis i saldo |
| POST `/game/trading/collect-accepted-offer` | `odbieraj_sprzedaż = TAK` i moduł handlu. Tylko własna oferta o stanie 2 z danymi kupującego. Czas w 1, identyfikator oferty w 2. Wymagamy zgodnego TradeOfferCollectedDTO, niezmienionej załogi miasta, wzrostu wyłącznie trade_tokens, następnie wolnego miejsca w kolejnym odczycie i zgodności salda |
| POST `/game/production/collect-any-production` — oddziały | `odbieraj_wojsko = TAK` i moduł szkolenia. Jedna lokalizacja, czas i znacznik 1, bez pola 4. Wymagamy gotowości i upływu czasu, zgodności sumy UnitRewardDTO z przyrostem oddziałów tego samego typu i zachowania pozostałych pozycji. Kolejny startup musi potwierdzić oddziały i kolejkę |
| POST `/game/building/finish-upgrade` | `odbieraj_ulepszenia = TAK` i moduł budowy. Obsługiwane przejścia dla koszar piechoty i farmy wiejskiej z brązu do epoki minojskiej. W polu 10 budynku sprawdzamy identyfikator 1, nazwę ulepszenia 2, kod 3, początek 4 i koniec 6. Dopiero po terminie i zwolnieniu pracowników wysyłamy lokalizację w 1 i czas w 2. Wymagamy tego samego budynku, nowej nazwy i poziomu, zgodnego położenia i obsady oraz kolejnego odczytu |

Implementacja nowych odbiorów jest w [collections.py](../src/rocbot/providers/collections.py). Ustawienia są domyślnie wyłączone. Brak spójnego wyniku po zmianie blokuje następną operację do wyjaśnienia.

W nagraniu farma domowa poziomu 6 miała 4 pracowników i produkcję trwającą 7200 s. Parametry innego poziomu, czasu i obsady sprawdzono na danych syntetycznych. Rozpoznanie nazwy budynku i receptury nadal ogranicza wysyłanie do wariantów ze znanym formatem. Brak bezpośredniego odczytu przyszłego plonu w analizowanych wpisach kolejki.

Żądanie kolejki farmy wysyła czas w 1 i jeden wpis w 2. Wpis zawiera lokalizację w 1, recepturę w 2, czas wyboru w 3, pracowników w 4 i puste pole 5. Obie operacje wymagają VoidResponse, danych dokładnie jednego budynku i braku aktualizacji magazynu w odpowiedzi. Każde następne zlecenie wymaga ponownego odczytu stanu.

Lista wariantów jest w [production.py](../src/rocbot/providers/production.py). Monety dotyczą Small i Average z nagrania, jedzenie receptur farm Rural i Domestic, a towary iron_pendant i bronze_bracelet dotyczą Artisan. Potwierdzeniem braku kosztu uzupełnienia w tej próbce jest brak zmiany magazynu i ponowne użycie pracowników. To obserwacja wersji klienta, bez formalnej gwarancji wydawcy. `czasy_produkcji` filtruje obsługiwane warianty. Wartości `plony_farmy_wiejskiej` z ACC.ini pozwalają porównać produkcję godzinową, ale nie odblokowują nowych receptur. Do zysków trafia tylko potwierdzony przyrost salda.

SQLite zapisuje zamiar przed żądaniem i wynik wstępny przed kolejnym odczytem. Standardowa weryfikacja wymaga zgodności aktywnych wpisów z ponownym startup, braku spadku znanych sald poza dokładnym kosztem szkolenia, niezmienionego premium i zgodności przyrostu lub przydziału. Unikalny klucz jest wyprowadzony z typu, celu i stanu wpisów. Dla pustej kolejki cel zawiera lokalizację, recepturę i saldo żywności. Powtórzenie identycznego stanu może spowodować pominięcie kolejnego startu. Zmiana numeru wznowienia nie kasuje zamiaru. Nie usuwaj bazy ani nie zmieniaj tożsamości konta w celu wymuszenia ponowienia.

### Utrata odpowiedzi

Przerwane połączenie, HTTP 408, 5xx oraz kod GENERAL_UNKNOWN po wysłaniu zapisu oznaczają brak dowodu, blokadę dalszych zmian i brak naliczenia zysku. Tak samo traktujemy przyjęty zapis, którego dowód nie pasuje do kolejnego odczytu. Blokadę kończy pełny odczyt wykonany co najmniej 300 s po wysłaniu, bo tyle klient gry czeka na odpowiedź. Do tego czasu bot tylko czyta i nie zwiększa licznika awarii.

| Stan po odczycie | Rozliczenie |
|---|---|
| Zgadza się z dowodem z odpowiedzi | Potwierdzone, zysk naliczony |
| To samo zlecenie nadal jest do wykonania | Odrzucone |
| Zlecenia nie ma już wśród możliwych działań | Wynik nieznany, bez zysku |
| Brak produkcji lub sald w odczycie, dostawca tylko do odczytu | Bez rozliczenia, dalej same odczyty |

Klucz rozliczonego zlecenia zostaje w bazie, więc w tym samym stanie miasta nie zostanie ono wysłane drugi raz. Dotyczy to także darmowych odbiorów. Błąd nawiązania połączenia nie jest utratą odpowiedzi. Żądanie nie wyszło, dlatego zamiar jest zwalniany. Odbiór wojska ma dodatkową ścieżkę porównania stanów opisaną poniżej.

### Uzgodnienie odbioru wojska po przerwie

W wersji 0.6.0 warunek z wiersza 352 kontrolował pełny zestaw i liczbę typów wiadomości. Wpis HTTP 200 na VPS nie zawiera listy tych typów. Nie da się z niego ustalić, czy brakowało wpisu, czy pojawił się dodatkowy. W 0.6.1 przy zwykłym sprawdzaniu pomijane są dodatkowe PoolTaskDTO, PlayerStatusIndicatorsDTO i QuestlinesDTO. Liczebność z nagród można sumować przy zgodnym typie, unikalnych pozycjach i zgodnej zmianie liczebności. Jeżeli w kolejce odczytano ilości, ich suma także musi się zgadzać.

Jeśli odpowiedzi nie można przypisać do odbioru, zapisujemy tylko liczniki rozpoznanych typów, a w SQLite stan odniesienia do uzgodnienia z kolejnym startup. Przy migracji automatycznie sprawdzamy tylko pauzę `uncertain` z jednym oczekującym `collect_units` bez dowodu na dostawcy eu_potwierdzone. Oryginalny odczyt musi pasować do klucza operacji wyliczonego z gotowych wpisów. Rozliczenie według zmiany stanu wymaga tego samego budynku, poziomu i liczby miejsc, dokładnego zestawu pozostałych wpisów, przyrostu właściwego typu w tych koszarach oraz w całym mieście równego sumie odebranych pozycji i niezmienionego premium. W tym porównaniu inne zasoby nie są dowodem odbioru. Oczekiwanie na zgodność nie zużywa limitu błędów logowania. Zlecenie nie jest powtarzane, a przy braku danych konto nadal wykonuje tylko odczyty. Jeśli dane są pełne, ale zmiana się nie zgadza, obowiązuje rozliczenie z rozdziału „Utrata odpowiedzi”.

## Wyłączone operacje

| Obszar | Brakujące informacje |
|---|---|
| Ratusz, skórki i zlecanie pracy warsztatów | Przykłady każdej receptury z ceną przed wyborem i po nim, liczba wolnych pracowników, dostępność, potwierdzenie produkcji specjalnej. Potrójne zlecenie Artisan zmienia salda monet i żywności |
| Rozpoczynanie budowy i ulepszeń, badania | Katalog kosztów i zależności, walidacja miejsca, odpowiedzi odmowy i kontroli ukończenia. Samo invest-on-technology nie potwierdza w odpowiedzi nowego stanu badań. Przy unlock-technology saldo premium zmalało o 5 |
| Incydenty | Znane są operacje dla jednej skrzyni. Nadal brakuje wymagań konkretnego zdarzenia przed wysłaniem ludzi, czasu ważności oraz niezależnego startup w trakcie i po zakończeniu. Rozpoznawanie obsady działa w odczycie miasta |
| Nagrody i kody | Brak `/game/daily-bonus/collect` w zbadanych wpisach. Potrzebne są jednoznaczne stany gotowości oraz odebrania, dokumentacja darmowej opcji i komunikaty o kodzie wykorzystanym lub wygasłym. questline/complete zawiera postęp zadań, którego nie można bezpiecznie wyliczyć z samej listy |
| Szkolenie częściowe, łucznicy i bitwy | Limit, straty i odbudowa oddziału, wolny dowódca, próby i dowód wyniku dla każdego trybu. W nagraniu complete-wave, validate i finish zwracają tylko VoidResponse |
| Sojusz, zakupy, wystawianie ofert i wydarzenia | Wymagania, ceny, waluty, prowizja, lista i ważność ofert, stan wkładu przed i po. Pojedyncze przykłady join, create-offer i collect-accepted-offer nie definiują tych warunków |
| Optymalizacja | [City Planner](https://github.com/bbqhax42/roc-city-planner/blob/main/cityplan.py) i [Hippodamus](https://hippodamus.net/) są odniesieniami dla progów, zasięgu, wag i wolnych pól. Lokalne rekomendacje dotyczą pojedynczej zmiany lub zamiany o takich samych wymiarach. Brakuje pełnych danych o efektach dynamicznych, ograniczeniach obrotu i produkcji godzinowej. Nie ma operacji przesuwania |
| Premium i zmiany nieodwracalne | Brak dopuszczonych żądań. Zezwolenia dotyczące zakupów lub klejnotów można testować w symulacji. Płatne przyspieszenie, usuwanie, opuszczanie sojuszu i zmiany konta pozostają niedostępne |
