# Kontrakt EU w RoCBot 0.3.1

## Co zostało sprawdzone

Źródłami są lokalne nagranie HAR przeglądarki z klientem 1.153.0, pomocniczy roc_stan.py oraz kod [RoC City Planner](https://github.com/bbqhax42/roc-city-planner). W dostępnych materiałach wydawcy i projektach społecznościowych nie znaleziono kompletnej oficjalnej specyfikacji API, SDK, REST, SOAP ani plików .proto dla tych operacji. Samo występowanie adresu w HAR nie wystarcza do jego włączenia. [Pomoc wydawcy o farmach](https://support.innogames.com/kb/RiseofCultures/en_DK/1028/What-do-the-farms-do) opisuje mechanikę, a nie kontrakt sieciowy.

Test lokalny HAR potwierdza dekodowanie stolicy, zgodność pól trzech odbiorów i trzech uzupełnień kolejek oraz odczyt dwóch odpowiedzi handlowych. Kolejność identyfikatorów w powtarzanych polach lokalizacji i pracowników może być inna. Porównanie sprawdza ich zestaw z licznością. W teście HAR kolejne stany powstają przez zastosowanie zmian z odpowiedzi. Jest tylko jedna odpowiedź startup. Niezależne potwierdzenie kolejnym startup, ponowne logowanie i błędy transportu przetestowano na danych syntetycznych przez HTTPX MockTransport. Nie zalogowano się do gry podczas prac.

## Połączenie i sesja

1. [client.py](https://github.com/bbqhax42/roc-city-planner/blob/main/client.py) i [planner.py](https://github.com/bbqhax42/roc-city-planner/blob/main/planner.py) opisują logowanie przez portal eu-play. Każde konto używa odrębnego AsyncClient, hasła z Docker Secrets i cookies w pamięci. Serwis sprawdza HTTPS i każde przekierowanie do eu0. Login portalowy z hasłem nie występuje w dostarczonym nagraniu.
2. POST JSON do `/core/api/account/play` na eu0 z BROWSER_SESSION i pustym wyborem świata. Odpowiedź wskazuje dynamiczny URL i worldId. Sprawdzane są domena gry, HTTPS, brak jawnego portu, zgodność świata z ACC.ini i identyfikator sesji. W nagraniu świat 2 wskazał eu2. Kod nie ustawia tego świata na stałe.
3. POST protobuf do wybranego serwera. Wersja pochodzi ze strony klienta, każde żądanie ma nowy UUID. Odczyty mają limit wielkości i pojedyncze ponowienie po przekroczeniu czasu. Zapisy nie są ponawiane. HTTP 429 i 5xx uwzględniają Retry-After wyrażony w sekundach lub datą HTTP.
4. HTTP 202 z polem 5 równym 555876709 na obsługiwanym odczycie powoduje trwałą pauzę z powodu możliwego konfliktu sesji. HTTP 401 nie rozróżnia niezawodnie wygaśnięcia i wejścia z telefonu. Wygasła sesja jest czyszczona, a ponowne logowanie następuje po skonfigurowanej zwłoce. Wartość 0 pozwala wymusić ręczne wznowienie. CAPTCHA, dodatkowa weryfikacja i blokada zatrzymują konto.
5. Przy starcie i zaplanowanej synchronizacji używany jest `/game/startup` z pustym ciałem. Jeśli odpowiedź nie zawiera wybranego miasta, dostawca odczytowy korzysta z `/game/city` z Timestamp w polu 2 i identyfikatorem w 3. Taki odczyt nie uprawnia do zapisu. Brak danych nie jest podstawą do tworzenia ofert.
6. Opcjonalne `/game/gamedesign` z polem 1 równym invalid pochodzi z plannera. W HAR jest tylko odpowiedź referencyjna bez katalogu budynków. Brak definicji wyłącza rekomendacje. Dla modułu handlu w wersji 1.153.0 potwierdzono `/game/trading/slots` z Timestamp w polu 1. TradeOfferSlotsDTO podaje listę w 1 i sumę w 2. To liczba wszystkich miejsc, bez wnioskowania o dostępności.

## Co odczytuje dekoder

[Format protobuf](https://protobuf.dev/programming-guides/encoding/) i [pb.py](https://github.com/bbqhax42/roc-city-planner/blob/main/pb.py) opisują kodowanie. Czytnik kontroluje zakresy, długości, typy wire i liczność pól. Koperta ma powtarzane pole 1 z Any zawierającym typ w 1 i dane w 2. Nie wykonujemy wyrażeń z gry i nie ładujemy pickle.

| Wiadomość | Użyte pola i ograniczenia |
|---|---|
| CityDTO | Typ w 3 lub 2, budynki 4, pracownicy 5, ekspansje 6. W ekspansji pozycja 2 i 3, wymiary 6 i 7. Pole 5 wyklucza grunt w budowie |
| BuildingDTO | Identyfikator 1/1/1, nazwa 2, pozycja 4 i 5, wpisy 6, obrót 9, rozmiar kolejki 11, skórka 15, poziom 18, zmiany kultury ze znakiem 21/2 |
| Wpis produkcji | Numer 1, receptura 2, czas 3, pozycja 6, znacznik ukończenia 7 i długość w sekundach 14. Pusty czas oznacza nieznany start. Koniec to start zaokrąglony w górę plus długość. Prognoza zwolnienia pracownika uwzględnia kolejne pozycje i nie przydziela go wcześniej |
| Pracownicy | Identyfikator w 1, rodzaj w 2, powiązanie z budynkiem 3/2. Po odblokowaniu handlu WorkersPush zawiera dodatkowe wpisy z polem 2 równym 1. Dekoder oddziela tę grupę od załogi miasta. Pracownik miasta z samym identyfikatorem lub jawnie zerowym typem jest wolny. Nierozpoznany typ lub przydział blokuje planowanie zależne od pracowników. Liczebność WorkersPush służy diagnostyce, przydziały pochodzą z CityDTO. Identyfikatory pracowników pozostają w pamięci |
| InventoryDTO, InventoryUpdateDTO | Wpisy 1, definicja Any w 1, nazwa ResourceDefinitionDTO w 1, saldo bezwzględne w 2. Odczyt obejmuje food, coins, premium, research_points, towary i inne zasoby. Pominięta liczba pozostaje nieznana. Wyraźne zero jest zapisywane |
| PlayerDTO, ResearchStateDTO | Epoka 6. W wierszach badań 1 identyfikator 2, kod stanu 3 i wkłady 4. Stan 2 jest używany tylko przez lokalny filtr wymagań |
| QuestlinesDTO i DailyBonusPush | Wiersze 1, nazwa 2, stan 3, wartości zadań 5. W bonusie indeks 1/3 i czas 1/4 nie wystarczają do potwierdzenia odbioru |
| CampaignStateDTO, UnitSquadDTO, CommandersDTO | Kody stanów regionów, surowe pole 2 jednostki według jej typu, identyfikatory dowódców. Pole oddziału nie jest interpretowane jako stan całej armii |
| AllianceCityDTO, AllianceProductionDTO | Typ miasta i nazwy produkcji w polu 2. Bez oceny kosztów wkładu |
| ChestEventDTO, SeasonPassEventDTO, TreasureHuntDTO, PlayerEncountersSeasonDTO | Nazwy i czasy końca wydarzeń, znaczniki czasu 5/6 oraz 3/4 odpowiednio dla skarbów i sezonów. Służą do planowania odczytu |
| BuildingDefinitionDTO | Wymiary 3 i 4, komponenty 5 i progi 11. Dla statycznego CultureComponentDTO zasięg 2 i emisja 3. Nieznane modyfikatory wyłączają szacowanie emisji |

Dane niepełne są zachowywane w historii ze znacznikiem stale. Reguły otrzymują tylko aktualną odpowiedź. Brak kolejki przy odczycie częściowym to null, pełny odczyt bez wpisów daje pustą listę. W SQLite szczegóły wszystkich pozycji są w snapshot, tabela production zawiera wyłącznie pozycje ze znanym końcem.

## Dopuszczone zapisy

Wymagany jest dostawca eu_potwierdzone, tryb wykonanie, właściwy moduł, stolica i dokładna wersja 1.153.0. Konieczne są aktualne salda food, coins i premium. Nie ma możliwości wskazania własnego URL ani przesłania dowolnego protobuf przez konfigurację.

| Operacja | Warunek, format i dowód |
|---|---|
| POST `/game/production/collect-any-production` | Powtarzane lokalizacje BuildingProductionLocationDTO w 1, Timestamp w 2, znacznik 1 w 3 i nazwa zasobu w 4. Dla monet z dwóch zaobserwowanych typów domów wymagany odstęp od początku naliczania. Dla farm i rzemieślnika wymagane są jednocześnie znacznik ukończenia oraz upływ czasu. Sprawdzane są VoidResponse, dokładny zestaw BuildingDTO, zniknięcie odebranych wpisów lub reset zegara monet i wzrost salda w InventoryUpdateDTO |
| POST `/game/production/queue` | Jeden wpis w 2 oraz czas w 1. Lokalizacja, taka sama receptura, czas, zbiór tych samych pracowników i puste pole 5. Tylko trzecie miejsce po dwóch pozycjach na czynnej farmie, bez dodatkowych pracowników i bez zmiany salda w odpowiedzi. Sprawdzane są zachowanie wcześniejszych wpisów, nowy numer, pozycja, receptura i czas trwania |

Lista wariantów jest w [production.py](../src/rocbot/providers/production.py). Monety dotyczą Small i Average z nagrania, jedzenie dwóch receptur farm Rural i Domestic, a towar iron_pendant dotyczy Artisan. Potwierdzeniem braku kosztu uzupełnienia w tej próbce jest brak zmiany magazynu i ponowne użycie pracowników. To obserwacja wersji klienta, bez formalnej gwarancji wydawcy. Nie wysyłamy żądania rozpoczynającego pustą kolejkę.

SQLite zapisuje zamiar przed żądaniem i wynik wstępny przed kolejnym odczytem. Dopiero zgodność aktywnych wpisów z ponownym startup, brak spadku znanych sald, niezmienione premium i zgodność przyrostu lub przydziału pozwalają rozliczyć operację. Unikalny klucz jest wyprowadzony z typu, celu i stanu wpisów. Utrata odpowiedzi po wysłaniu oznacza brak dowodu, blokadę dalszych zmian oraz brak naliczenia zysku. Zmiana numeru wznowienia nie kasuje zamiaru. W tej wersji nie istnieje potwierdzona metoda odzyskania utraconego potwierdzenia od serwera. Nie usuwaj bazy ani nie zmieniaj tożsamości konta w celu wymuszenia ponowienia.

## Wyłączone operacje

| Obszar | Brakujące informacje |
|---|---|
| Ratusz, skórki, puste farmy, warsztaty | Przykłady każdej receptury z ceną przed wyborem i po nim, liczba wolnych pracowników, dostępność, potwierdzenie produkcji specjalnej. Potrójne zlecenie Artisan zmienia salda monet i żywności |
| Budowa, ulepszenia, badania | Katalog kosztów i zależności, walidacja miejsca, odpowiedzi odmowy i kontroli ukończenia. Samo invest-on-technology nie potwierdza w odpowiedzi nowego stanu badań. Przy unlock-technology saldo premium zmalało o 5 |
| Nagrody i kody | Jednoznaczne stany gotowości oraz odebrania, dokumentacja darmowej opcji i komunikaty o kodzie wykorzystanym lub wygasłym. questline/complete zawiera postęp zadań, którego nie można bezpiecznie wyliczyć z samej listy |
| Wojsko i bitwy | Limit, straty i odbudowa oddziału, wolny dowódca, próby i dowód wyniku dla każdego trybu. W nagraniu complete-wave, validate i finish zwracają tylko VoidResponse |
| Sojusz, handel i wydarzenia | Wymagania, ceny, waluty, prowizja, lista i ważność ofert, stan wkładu przed i po. Pojedyncze przykłady join, create-offer i collect-accepted-offer nie definiują tych warunków |
| Optymalizacja | [City Planner](https://github.com/bbqhax42/roc-city-planner/blob/main/cityplan.py) i [Hippodamus](https://hippodamus.net/) są odniesieniami dla progów, zasięgu, wag i wolnych pól. Lokalne rekomendacje dotyczą pojedynczej zmiany lub zamiany o takich samych wymiarach. Brakuje pełnych danych o efektach dynamicznych, ograniczeniach obrotu i produkcji godzinowej. Nie ma operacji przesuwania |
| Premium i zmiany nieodwracalne | Brak dopuszczonych żądań. Zezwolenia dotyczące zakupów lub klejnotów można testować w symulacji. Płatne przyspieszenie, usuwanie, opuszczanie sojuszu i zmiany konta pozostają niedostępne |
