# Kontrakt EU w RoCBot 0.5.0

## Co zostało sprawdzone

Źródłami są lokalne nagrania HAR przeglądarki z klientem 1.153.0, pomocniczy roc_stan.py oraz kod [RoC City Planner](https://github.com/bbqhax42/roc-city-planner). W dostępnych materiałach wydawcy i projektach społecznościowych nie znaleziono kompletnej oficjalnej specyfikacji API, SDK, REST, SOAP ani plików .proto dla tych operacji. Samo występowanie adresu w HAR nie wystarcza do jego włączenia. [Pomoc wydawcy o farmach](https://support.innogames.com/kb/RiseofCultures/en_DK/1028/What-do-the-farms-do) opisuje mechanikę, a nie kontrakt sieciowy.

Pierwsze nagranie pozwoliło sprawdzić dekodowanie stolicy, pola trzech odbiorów i trzech uzupełnień kolejek oraz odczyt dwóch odpowiedzi handlowych. Dwa pliki z poprzedniego etapu mają te same 48 wpisów pod `/game/`. Pokazują odbiór monet i trzy osobne zlecenia tej samej receptury na farmie domowej po 7200 s każde. Nie zaobserwowano wyboru 2 ani 10 minut na farmie wiejskiej.

Kolejność identyfikatorów w powtarzanych polach lokalizacji i pracowników może być inna. Porównanie sprawdza ich zestaw z licznością. W teście HAR kolejne stany powstają przez zastosowanie zmian z odpowiedzi. Jest tylko jedna odpowiedź startup. Niezależne potwierdzenie kolejnym startup, ponowne logowanie i błędy transportu przetestowano na danych syntetycznych przez HTTPX MockTransport. Nie zalogowano się do gry podczas prac.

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
4. HTTP 202 z polem 5 równym 555876709 na obsługiwanym odczycie powoduje trwałą pauzę z powodu możliwego konfliktu sesji. HTTP 401 nie rozróżnia niezawodnie wygaśnięcia i wejścia z telefonu. Wygasła sesja jest czyszczona, a ponowne logowanie następuje po skonfigurowanej zwłoce. Wartość 0 pozwala wymusić ręczne wznowienie. CAPTCHA, dodatkowa weryfikacja i blokada zatrzymują konto.
5. Przy każdym logowaniu i w każdym cyklu używany jest `/game/startup` z pustym ciałem. Jeśli odpowiedź nie zawiera wybranego miasta, dostawca odczytowy korzysta z `/game/city` z Timestamp w polu 2 i identyfikatorem w 3. Odczytujemy wtedy dane konta z bieżącego startup i dane miasta z osobnej odpowiedzi. Brak wpisów produkcji w takiej odpowiedzi pozostaje nieznany. Taki odczyt nie uprawnia do zapisu. Brak danych nie jest podstawą do tworzenia ofert.
6. Przy każdym logowaniu pobieramy `/game/gamedesign` z polem 1 równym invalid według przykładu z plannera. Katalog dotyczy bieżącej sesji i jest niezależny od listy włączonych modułów. W HAR jest tylko odpowiedź referencyjna bez katalogu budynków. Brak definicji wyłącza rekomendacje. W wersji 1.153.0 odczyt `/game/trading/slots` z Timestamp w polu 1 odbywa się po zalogowaniu, a przy włączonym module handlu również w kolejnych cyklach. TradeOfferSlotsDTO podaje listę w 1 i sumę w 2. Liczbę wolnych miejsc określamy wyłącznie przy spójnych numerach pozycji i jawnie pustym polu 2.

## Co odczytuje dekoder

[Format protobuf](https://protobuf.dev/programming-guides/encoding/) i [pb.py](https://github.com/bbqhax42/roc-city-planner/blob/main/pb.py) opisują kodowanie. Czytnik kontroluje zakresy, długości, typy wire i liczność pól. Koperta ma powtarzane pole 1 z Any zawierającym typ w 1 i dane w 2. Nie wykonujemy wyrażeń z gry i nie ładujemy pickle.

| Wiadomość | Użyte pola i ograniczenia |
|---|---|
| CityDTO | Typ w 3 lub 2, budynki 4, pracownicy 5, ekspansje 6. W ekspansji pozycja 2 i 3, wymiary 6 i 7. Pole 5 wyklucza grunt w budowie |
| BuildingDTO | Identyfikator 1/1/1, nazwa 2, pozycja 4 i 5, wpisy 6, obrót 9, rozmiar kolejki 11, skórka 15, poziom 18, zmiany kultury ze znakiem 21/2 |
| Wpis produkcji | Numer 1, receptura 2, czas 3, pozycja 6, znacznik ukończenia 7 i długość w sekundach 14. Pusty czas oznacza nieznany start. Koniec to start zaokrąglony w górę plus długość. Prognoza zwolnienia pracownika uwzględnia kolejne pozycje i nie przydziela go wcześniej |
| Pracownicy | Identyfikator w 1, rodzaj w 2, powiązanie z budynkiem 3/2. Po odblokowaniu handlu WorkersPush zawiera dodatkowe wpisy z polem 2 równym 1. Dekoder oddziela tę grupę od załogi miasta. Pracownik miasta z samym identyfikatorem lub jawnie zerowym typem jest wolny. Nierozpoznany typ lub przydział blokuje planowanie zależne od pracowników. Pracownik typu 0 z przydziałem o polach 1 równym 2 oraz 3 z numerem incydentu pozostaje zajęty. Przydziały pochodzą z CityDTO. Po starcie pustej farmy dodatkowo sprawdzana jest pełna lista przydziałów miejskich w WorkersPush. Identyfikatory pracowników pozostają w pamięci |
| InventoryDTO, InventoryUpdateDTO | Wpisy 1, definicja Any w 1, nazwa ResourceDefinitionDTO w 1, saldo bezwzględne w 2. Odczyt obejmuje food, coins, premium, research_points, towary i inne zasoby. Pominięta liczba pozostaje nieznana. Wyraźne zero jest zapisywane |
| PlayerDTO, ResearchStateDTO | Epoka 6. W wierszach badań 1 identyfikator 2, kod stanu 3 i wkłady 4. Stan 2 jest używany tylko przez lokalny filtr wymagań |
| QuestlinesDTO i DailyBonusPush | Wiersze 1, nazwa 2, stan 3, wartości zadań 5. W bonusie indeks 1/3 i czas 1/4 nie wystarczają do potwierdzenia odbioru |
| PlayerIncidentsDTO, CityIncidentsDTO | Lista miast w polu 1 gracza lub osobne wiadomości miast. Odczytujemy typ miasta w 1 i listę incydentów w 2. Każdy incydent musi wskazywać typ w 2 i to samo miasto w 3. Pomijamy dane sojuszu. Brak jednoznacznego miasta daje brak danych |
| CampaignStateDTO, UnitSquadDTO, CommandersDTO | Kody stanów regionów, suma pól 2 dla wszystkich wpisów danego typu, odciski oddziałów z ich przydziałami, identyfikatory dowódców. Pole oddziału nie jest interpretowane jako stan całej armii |
| AllianceCityDTO, AllianceProductionDTO | Typ miasta i nazwy produkcji w polu 2. Bez oceny kosztów wkładu |
| ChestEventDTO, SeasonPassEventDTO, TreasureHuntDTO, PlayerEncountersSeasonDTO | Nazwy i czasy końca wydarzeń, znaczniki czasu 5/6 oraz 3/4 odpowiednio dla skarbów i sezonów. Służą do planowania odczytu |
| BuildingDefinitionDTO | Wymiary 3 i 4, komponenty 5 i progi 11. Dla statycznego CultureComponentDTO zasięg 2 i emisja 3. Nieznane modyfikatory wyłączają szacowanie emisji |

Dane niepełne są zachowywane w historii ze znacznikiem stale. Reguły otrzymują tylko aktualną odpowiedź. Brak kolejki przy odczycie częściowym to null, pełny odczyt bez wpisów daje pustą listę. W SQLite szczegóły wszystkich pozycji są w snapshot, tabela production zawiera wyłącznie pozycje ze znanym końcem.

## Dopuszczone zapisy

Wymagany jest dostawca eu_potwierdzone, tryb wykonanie, właściwy moduł, stolica i dokładna wersja 1.153.0. Konieczne są aktualne salda food, coins i premium. Nie ma możliwości wskazania własnego URL ani przesłania dowolnego protobuf przez konfigurację.

| Operacja | Warunek, format i dowód |
|---|---|
| POST `/game/production/collect-any-production` | Powtarzane lokalizacje BuildingProductionLocationDTO w 1, Timestamp w 2, znacznik 1 w 3 i nazwa zasobu w 4. Dla monet z dwóch zaobserwowanych typów domów wymagany odstęp od początku naliczania. Dla farm i rzemieślnika wymagane są jednocześnie znacznik ukończenia oraz upływ czasu. Sprawdzane są VoidResponse, dokładny zestaw BuildingDTO, zniknięcie odebranych wpisów lub reset zegara monet i wzrost salda w InventoryUpdateDTO |
| POST `/game/production/queue` — start | Tylko po ustawieniu `start_pustych_farm = TAK`. Farma domowa bez skórki, pusta kolejka ze znaną dodatnią pojemnością, brak przydzielonych pracowników. Czas i liczba wymaganych osób pochodzą z aktywnej kolejki o tej samej definicji, poziomie i znanej recepturze w bieżącym mieście. Potrzeba tylu wolnych osób ponad rezerwę. Brak zgodnej próbki lub rozbieżność powoduje pominięcie startu. WorkersPush musi potwierdzić dokładnie ich przydział, a BuildingDTO nowy numer, pozycję, czas rozpoczęcia, recepturę i długość produkcji |
| POST `/game/production/queue` — uzupełnienie | Na czynnej farmie domowej można dodać drugą pozycję. Trzecią można dodać po dwóch identycznych pozycjach Domestic lub Rural. Obowiązuje aktualny limit miejsc, czas z pola 14 i przydział z CityDTO. Nie kupujemy dodatkowych miejsc. Sprawdzamy poprzednie wpisy, nowy numer, pozycję i czas trwania |
| POST `/game/trading/collect-accepted-offer` | `odbieraj_sprzedaż = TAK` i moduł handlu. Tylko własna oferta o stanie 2 z danymi kupującego. Czas w 1, identyfikator oferty w 2. Wymagamy zgodnego TradeOfferCollectedDTO, niezmienionej załogi miasta, wzrostu wyłącznie trade_tokens, następnie wolnego miejsca w kolejnym odczycie i zgodności salda |
| POST `/game/production/collect-any-production` — oddziały | `odbieraj_wojsko = TAK` i moduł szkolenia. Jedna lokalizacja, czas i znacznik 1, bez pola 4. Wymagamy gotowości i upływu czasu, zgodności UnitRewardDTO z każdym UnitSquadDTO oraz pozostałych pozycji. Kolejny startup musi potwierdzić oddziały i kolejkę |
| POST `/game/building/finish-upgrade` | `odbieraj_ulepszenia = TAK` i moduł budowy. Obsługiwane przejście dla koszar piechoty z brązu do epoki minojskiej. W polu 10 budynku sprawdzamy identyfikator 1, nazwę ulepszenia 2, kod 3, początek 4 i koniec 6. Dopiero po terminie i zwolnieniu pracowników wysyłamy lokalizację w 1 i czas w 2. Wymagamy tego samego budynku, nowej nazwy i poziomu, zgodnego położenia i obsady oraz kolejnego odczytu |

Implementacja nowych odbiorów jest w [collections.py](../src/rocbot/providers/collections.py). Ustawienia są domyślnie wyłączone. Brak spójnego wyniku po zmianie blokuje następną operację do wyjaśnienia.

W nagraniu farma domowa poziomu 6 miała 4 pracowników i produkcję trwającą 7200 s. Parametry innego poziomu, czasu i obsady sprawdzono na danych syntetycznych. Rozpoznanie nazwy budynku i receptury nadal ogranicza wysyłanie do wariantów ze znanym formatem. Brak bezpośredniego odczytu przyszłego plonu w analizowanych wpisach kolejki.

Żądanie kolejki wysyła czas w 1 i jeden wpis w 2. Wpis zawiera lokalizację w 1, recepturę w 2, czas wyboru w 3, pracowników w 4 i puste pole 5. Obie operacje wymagają VoidResponse, danych dokładnie jednego budynku i braku aktualizacji magazynu w odpowiedzi. Każde następne zlecenie wymaga ponownego odczytu stanu.

Lista wariantów jest w [production.py](../src/rocbot/providers/production.py). Monety dotyczą Small i Average z nagrania, jedzenie dwóch receptur farm Rural i Domestic, a towar iron_pendant dotyczy Artisan. Potwierdzeniem braku kosztu uzupełnienia w tej próbce jest brak zmiany magazynu i ponowne użycie pracowników. To obserwacja wersji klienta, bez formalnej gwarancji wydawcy. `czasy_produkcji` filtruje obsługiwane warianty. Wartości `plony_farmy_wiejskiej` z ACC.ini pozwalają porównać produkcję godzinową, ale nie odblokowują nowych receptur. Do zysków trafia tylko potwierdzony przyrost salda.

SQLite zapisuje zamiar przed żądaniem i wynik wstępny przed kolejnym odczytem. Dopiero zgodność aktywnych wpisów z ponownym startup, brak spadku znanych sald, niezmienione premium i zgodność przyrostu lub przydziału pozwalają rozliczyć operację. Unikalny klucz jest wyprowadzony z typu, celu i stanu wpisów. Dla pustej kolejki cel zawiera lokalizację, recepturę i saldo żywności. Powtórzenie identycznego stanu może spowodować pominięcie kolejnego startu. Utrata odpowiedzi po wysłaniu oznacza brak dowodu, blokadę dalszych zmian oraz brak naliczenia zysku. Zmiana numeru wznowienia nie kasuje zamiaru. W tej wersji nie istnieje potwierdzona metoda odzyskania utraconego potwierdzenia od serwera. Nie usuwaj bazy ani nie zmieniaj tożsamości konta w celu wymuszenia ponowienia.

## Wyłączone operacje

| Obszar | Brakujące informacje |
|---|---|
| Ratusz, skórki, start farm wiejskich, inne warianty domowych, warsztaty | Przykłady każdej receptury z ceną przed wyborem i po nim, liczba wolnych pracowników, dostępność, potwierdzenie produkcji specjalnej. Potrójne zlecenie Artisan zmienia salda monet i żywności |
| Rozpoczynanie budowy i ulepszeń, badania | Katalog kosztów i zależności, walidacja miejsca, odpowiedzi odmowy i kontroli ukończenia. Samo invest-on-technology nie potwierdza w odpowiedzi nowego stanu badań. Przy unlock-technology saldo premium zmalało o 5 |
| Incydenty | Znane są operacje dla jednej skrzyni. Nadal brakuje wymagań konkretnego zdarzenia przed wysłaniem ludzi, czasu ważności oraz niezależnego startup w trakcie i po zakończeniu. Rozpoznawanie obsady działa w odczycie miasta |
| Nagrody i kody | Brak `/game/daily-bonus/collect` w zbadanych wpisach. Potrzebne są jednoznaczne stany gotowości oraz odebrania, dokumentacja darmowej opcji i komunikaty o kodzie wykorzystanym lub wygasłym. questline/complete zawiera postęp zadań, którego nie można bezpiecznie wyliczyć z samej listy |
| Zlecanie szkolenia i bitwy | Limit, straty i odbudowa oddziału, wolny dowódca, próby i dowód wyniku dla każdego trybu. W nagraniu complete-wave, validate i finish zwracają tylko VoidResponse |
| Sojusz, zakupy, wystawianie ofert i wydarzenia | Wymagania, ceny, waluty, prowizja, lista i ważność ofert, stan wkładu przed i po. Pojedyncze przykłady join, create-offer i collect-accepted-offer nie definiują tych warunków |
| Optymalizacja | [City Planner](https://github.com/bbqhax42/roc-city-planner/blob/main/cityplan.py) i [Hippodamus](https://hippodamus.net/) są odniesieniami dla progów, zasięgu, wag i wolnych pól. Lokalne rekomendacje dotyczą pojedynczej zmiany lub zamiany o takich samych wymiarach. Brakuje pełnych danych o efektach dynamicznych, ograniczeniach obrotu i produkcji godzinowej. Nie ma operacji przesuwania |
| Premium i zmiany nieodwracalne | Brak dopuszczonych żądań. Zezwolenia dotyczące zakupów lub klejnotów można testować w symulacji. Płatne przyspieszenie, usuwanie, opuszczanie sojuszu i zmiany konta pozostają niedostępne |
