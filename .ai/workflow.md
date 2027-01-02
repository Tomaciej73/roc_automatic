# Praca nad RoCBot 0.16.1

## Schemat protokołu, odmowy i utracone odpowiedzi — 2026-12-31

- Schemat pochodzi z publicznego klienta WebGL 1.153.0, bez logowania. Sposób odtworzenia, znaczenie danych i instrukcja nagrywania są w [protocol.md](../docs/protocol.md). Ta instrukcja zastępuje listę trzech osobnych plików HAR z 30 grudnia.
- W kodzie używaj nazw z `rocbot.protocol.names`, na przykład `BuildingDTO.LEVEL`. Po dodaniu lub usunięciu importu uruchom `PYTHONPATH=src python -m rocbot.protocol.extract` bez argumentów. Zgodność pliku ze schematem i kodem sprawdza `test_names_match_schema_and_code`.
- Nagrania przeglądaj dekoderem `PYTHONPATH=src python -m rocbot.protocol.har nagranie.har`. Wynik ma ukryte tokeny i nicki, ale nadal opisuje konto, więc nie trafia do repozytorium.
- Samą zamianę numerów na nazwy sprawdzono na trzech nagraniach. Raporty `rocbot.har` były identyczne z wersją 0.6.1. Zmiany odczytu miasta i obsługi odmów mają osobne testy.
- Zapis można zaplanować od nowa tylko wtedy, gdy na pewno nie został wykonany: serwer odmówił z powodu sesji, limitu lub blokady współbieżności albo httpx zgłosił `ConnectError` lub `ConnectTimeout`. Te dwa błędy powstają przed wysłaniem pierwszego bajtu. Każdy inny błąd transportu oznacza, że serwer mógł wykonać zlecenie.
- Rozliczanie zapisów według stanu miasta jest w commitach 2fbce26, f2423ae, 84d8f04 i 9acce04, a jego opis w commicie „docs: rozliczanie zapisów według stanu miasta”. Całość można cofnąć przez `git revert` tych pięciu commitów, od najnowszego. Na klonie przeszło to bez konfliktów i z kompletem testów.
- Testy poprawek sprawdzono, celowo psując poprawiony kod. Każda taka zmiana została wykryta. Zmiany przejrzeli też niezależni recenzenci, w trzech rundach i na zamrożonej kopii. Z 32 zgłoszeń potwierdzono 30 i wszystkie poprawiono. Twierdzenia o kliencie gry w protocol.md sprawdzono drugi raz w jego kodzie.
- Żadne nagranie nie zawiera odmowy serwera. Znaczenie kodów i statusów pochodzi z kodu klienta, a testy odmów są syntetyczne. Przy pierwszej odmowie na VPS porównaj log z tabelą w protocol.md.
- Przeszły 373 testy w obrazie verify, 339 na Windows, Ruff i formatowanie. Test scripts/smoke.sh przeszedł na czystej kopii z `.env.example`, tymczasowym obrazem i wyłączonymi kontami. Obrazu rocbot:0.7.0 nie utworzono, więc pierwszy start zbuduje go z bieżącego kodu. Format ACC.ini się nie zmienił. Prywatnej konfiguracji nie odczytywano.

## Odbiór wojska po HTTP 200 — 2026-12-31

- W commicie 0d768f7 wiersz 352 collections.py sprawdzał liczby typów wiadomości. Na zrzucie widać HTTP 200 i pauzę z powodu niezgodności. Nie zakładaj konkretnego dodatkowego typu bez licznika w JSONL.
- Lokalne testy obejmują odpowiedź z metadanymi, sumą nagród, nieznanym typem i niezgodnymi przyrostami. Zmiana liczebności w innych koszarach nie rozlicza odbioru. Oryginalny stan musi pozostać trwały po kolejnych odczytach i restartach.
- W obrazach bez sieci na jednej testowej bazie odtworzono pauzę 0.6.0 i jeden oczekujący odbiór. 0.6.1 odczytał stan syntetyczny, rozliczył zmianę 1 → 24 i zakończył z zerem oczekujących operacji. Sprawdzono 240 testów Docker, Ruff, Compose, init.d i lokalne ACC.ini. Wynik na VPS nadal wymaga potwierdzenia.
- Proponowany commit `fix: 0.6.1 - uzgadnianie odbioru wojska i grupowanie pominiętych wariantów farm`.

## Sesje, katalog i odbiory — 2026-12-31

- W MFBot/Common/Server.cs funkcja HandleBasicServerErrors czyści sesję i może ponowić komendę. RoCBot odczekuje wznowienie_sesji_po, respektuje godzinowy limit i pobiera świeży stan. Zamiary sprzed konfliktu rozlicza przez porównanie dowodu, bez powtarzania zapisu.
- Sprawdzono migrację 0.5.0 → 0.6.0 na dwóch obrazach z wyłączoną siecią i tym samym testowym katalogiem SQLite. Odzyskano termin po konflikcie bez zmiany numeru wznowienia, limit logowań i jeden nierozliczony zamiar. Powtórny restart zachował termin.
- Testy wykorzystują jawne pola z ograniczonego wyciągu z katalogu oraz odpowiedzi syntetyczne. Koszt w wyciągu 0.5.0 został ukryty. Porównanie dowodów szkolenia offline na dwóch HAR wykonano z kosztami wynikającymi z różnic sald, co nie stanowi niezależnego sprawdzenia ceny przed zleceniem.
- Zweryfikowano offline odbiór ulepszenia i produkcji Stonehenge, dwa odbiory zapłaty i trzy kolejki koszar. Szczegóły w docs/contract.md. Przed włączeniem wykonania na VPS porównać prognozę kosztów i obsady z rzeczywistym stanem. Start pustych farm i koszar jest opcjonalny.
- Przeszło 190 testów w Windows i 224 w obrazie verify, Ruff oraz testy scripts/release.sh. Prywatna konfiguracja przeszła kontrolę offline bez logowania. Nie wdrażano na VPS.

## Odbiory i analiza nagrania — 2026-12-30

- Nagranie z godz. 18:25 zawiera 152 wpisy pod /game/ i tylko jeden startup. Sprawdzono offline budowę żądania odbioru sprzedaży i zakończenia ulepszenia, stan pracowników w WorkersPush, zgodność UnitRewardDTO i UnitSquadDTO we wszystkich czterech odbiorach oraz powiązanie kolejnych etapów incydentu. Zestawienie ilości i cen znajduje się w [kontrakcie](../docs/contract.md).
- Zmiany w ACC.ini obejmują odbieraj_sprzedaż, odbieraj_wojsko i odbieraj_ulepszenia. Domyślne NIE. Przy pierwszym teście na VPS włącz symulację i odpowiednie moduły. Każdy nowy odbiór musi mieć własne potwierdzenie i kolejny odczyt stanu.
- Po zalogowaniu z diagnostyką uruchom `docker compose exec -T roc python -m rocbot.catalog > katalog.json`. Sprawdź dostępne typy i definicje. Katalogu z samego HAR nie dało się odczytać z powodu odpowiedzi referencyjnej. Unikaj przyjmowania cen i czasów z nagrania za stałe.
- Obraz 0.5.0 przeszedł 207 testów verify oraz testy scripts/release.sh. W kontenerze z wyłączoną siecią zweryfikowano prywatny ACC.ini i wynik raportu rocbot.har. Nie wykonano operacji na VPS ani w grze.

## Pełny odczyt po zalogowaniu — 2026-12-30

- Każde logowanie wymaga świeżego startup, gamedesign i na obsługiwanej wersji klienta odczytu miejsc handlowych. Moduły w ACC.ini sterują zadaniami. Nie włączaj wszystkich zadań w celu odświeżenia danych.
- Przy każdym cyklu przelicz stan na podstawie nowej odpowiedzi. Poziom, pojemność kolejki i wpisy pochodzą z BuildingDTO, a przydziały i liczba pracowników z CityDTO. Stare dane są dostępne do historii i porównania w DEBUG. Nie planuj na ich podstawie.
- Sprawdzono 197 testów w Docker verify, w tym ponowne logowanie po HTTP 401, zmianę poziomu, czasu (także niepełne minuty), obsady, pojemności i salda. Zweryfikowano oba lokalne HAR. W każdym rozpoznano ten sam jeden start oraz dwa uzupełnienia. Zmiany po ulepszeniu nadal wymagają porównania z grą.
- Pola `czasy_produkcji` i `plony_farmy_wiejskiej` w lokalnej konfiguracji pozostawiono bez ograniczeń i ręcznych prognoz. Próby na VPS zaczynaj w symulacji. Obraz 0.4.1 wymaga zgodnego ROC_VERSION przy ręcznym użyciu Compose.

## Weryfikacja 2026-12-30

- Testy w obrazie verify obejmują 192 przypadki, Ruff i formatowanie. Dwa testy procesu sprawdzają, czy odrzucenie wszystkich profili przez błędy nazw lub hasła usuwa znacznik gotowości. Do testów cyklu usługi używamy osobnego projektu Compose z wyłączonymi kontami.
- Przed aktualizacją sprawdź `tryb`. Starszy wpis `moduły = ALL` włącza już moduły. Przełącznik TAK ustawia AUTO tylko wtedy, gdy brakuje klucza priorytetów. Walidator `python -m rocbot.check_config` wymaga prawidłowej konfiguracji wszystkich kont i dostępu do pliku haseł. Skrypt usługi dodaje `--allow-partial`, aby poprawne konta mogły działać niezależnie.
- Skrypty start i restart pobierają numer z VERSION. Przed ręcznym użyciem Compose uzgodnij ROC_VERSION w lokalnym .env. W teście sprawdzamy udaną budowę brakującego tagu, zachowanie starego kontenera po błędzie budowy lub walidacji i trwałość SQLite.
- W obu ostatnich plikach zweryfikowano identyczne 48 wpisów gry. Odczyt stolicy dał 40 budynków, 24 wpisy produkcji i 5 wolnych osób z 17. Trzy operacje na farmie domowej dotyczyły po 120 minut. Rezerwa 2 w lokalnej konfiguracji pozostawia 3 osoby do pracy, co nie wystarcza do powtórzenia startu. Testy niezależnego odczytu po każdej zmianie korzystają z syntetycznych odpowiedzi.
- Nowe nagrania zapisuj osobno, według [instrukcji](../docs/protocol.md#jak-nagrać-har). Eksportuj przed odświeżeniem strony, bo Chrome usuwa wtedy treść wcześniejszych odpowiedzi. Przydadzą się `wiejska.har` (start pustej farmy i wybór kolejno 2, 10 i 60 min), `bonus.har` (darmowy odbiór dzienny) oraz `incydent.har` (rozwiązanie, przydział pracowników i odbiór). Do dziennika przenoś wyłącznie wyniki zbiorcze z lokalnego `python -m rocbot.har`. Nie dodawaj surowego pliku do repozytorium.

## Rozpoznawanie kont od 0.3.1

Migracja 4 dodaje indeks na części starego identyfikatora po pierwszym ukośniku. Pole to zawiera świat, miasto i skrót loginu. Pole `accounts.account` zachowuje dotychczasową wartość. Nowe klucze mają trzy części. W kodzie korzystającym z danych po odtworzeniu konta używaj `store.key_for(a)`, w statusie `account_key(db, a)`. Funkcja `identity(a)` określa bieżący format i nie uwzględnia kluczy starszych profili.

Testy w test_identity.py obejmują schematy 1–3, zmianę sekcji, rotację klucza, wznowienie z dowodem operacji i konflikt kilku historii. Przypadek konfliktu ma zatrzymać wyłącznie ten profil bez zmiany jego wierszy. Sprawdź zarówno `[Baza]` w DEBUG, jak i status. Przed przenosinami zatrzymaj źródłową instancję i zachowaj cały katalog danych.

Weryfikacja 0.3.1 objęła 165 testów w obrazie verify, Ruff, lokalną budowę oraz testy scripts/release.sh dla Docker Compose i init.d. W dodatkowym teście obraz 0.2.0 zapisał syntetyczny profil w SQLite ze schematem 3. Obraz 0.3.1 dwukrotnie otworzył tę bazę po zmianie nazwy sekcji i klucza hasła. Pozostały jeden profil, termin, blokada kolejnej próby logowania i nierozliczona operacja z dowodem. Oba kontenery działały bez sieci. Konsola i JSONL wyświetliły zgodnie 1 wolnego i 16 zajętych. To liczby z testu lokalnego.

## Diagnostyka 0.3.0

W logu użytkownika z wersji 0.2.0 widać prawidłowe logowanie i pobranie stolicy. Konto wyświetlało alias nagłówka sekcji. Pole alias_logów zmienia wyłącznie warstwę prezentacji. Nigdy nie zmieniaj tożsamości SQLite w celu zmiany etykiety.

W lokalnym HAR pierwsza lista ma 17 wpisów. Po rozpoczęciu produkcji u rzemieślnika pozostaje 1 wolny pracownik. Po odblokowaniu handlu kolejne WorkersPush mają 21 wpisów, w tym 4 z polem 2 równym 1. Podstawienie tych list do dekodera miasta odtwarza brak danych w poprzedniej wersji i daje 1 wolnego z 17 po rozdzieleniu grup. Przyczyna na VPS wymaga odczytu bieżącego zdarzenia roster. Do dalszej analizy wystarczą zdarzenia roster, queue, startup i snapshot z roc.jsonl po usunięciu prywatnych danych.

## Budowanie lokalne w 0.2.1

Compose ma jawne `pull_policy: build` i używa Dockerfile z katalogu projektu. W dwóch odrębnych projektach testowych z wyłączonymi kontami i nowymi lokalnymi tagami sprawdzono `docker compose up -d` po zmianie oraz `docker compose up -d --build --pull never` na konfiguracji 0.2.0. W obu przypadkach obraz powstał lokalnie, bez próby pobrania RoCBot z rejestru. Kontenery przeszły kontrolę zdrowia. Sprawdzono też `docker compose build roc` i wersję 0.2.1 wewnątrz zbudowanego obrazu.

## Źródła i granice

Repozytorium bazowe roc_automatic 0.1.0-pre.2, projekt referencyjny mfbot 7334ef5c, lokalny roc_stan.py, HAR klienta 1.153.0. Pliki prywatne pozostają poza Git i kontekstem Dockera. Do diagnostyki używać wyłącznie lokalnych agregatów. Nie odtwarzać sesji z nagrań. Zmiany wersji klienta wymagają ponownego potwierdzenia formatów.

## Wnioski z MFBot/Common

| Plik | Przeniesienie wzorca |
|---|---|
| Bot.cs | Walidacja sekcji i odrębny cykl życia każdego konta w app.serve |
| Account.cs | AcquireAccountLock, Send, Pause, executeBotLoopIteration i oszczędności odpowiadają Runner, blokadzie, polityce rezerw i trwałej pauzie |
| Server.cs | Osobny klient HTTP i sesja, walidacja świata, ograniczenie liczby logowań, rozdzielenie utraty sesji od odmowy i błędu sieci |
| Response.cs | DecodeRawResponse i ApplyResponseData rozdzielone na kontrolę wire, typowane DTO i weryfikację skutku |
| ThreadManager.cs | Anulowanie przez asyncio, zamknięcie przez AsyncExitStack, jeden termin APScheduler na konto |
| FortressTasker.Resources.cs | Gotowość odbioru z kolejki i sprawdzanie zmiany salda |
| FortressTasker.Buildings.cs | Najpierw wymagania i oszczędności, potem wybór według kolejności |
| FortressTasker.Units.cs | CanTrain obejmuje miejsce, koszty, szkolonych i stan bieżący |
| ArenaTasker.cs | Filtry przed wyborem walki i uwzględnienie oczekiwania |
| GuildTasker.cs | Osobny moduł i terminy sojuszu |
| RewardTasker.cs | Odrzucenie wygasłych ofert, deduplikacja oraz ponowna synchronizacja po odbiorze |

## Procedura po zmianie klienta

1. Sprawdzić stan Git, wersję, rozmiar i kompletność lokalnego HAR. Uruchomić `rocbot.protocol.extract` na nagraniu ładowania gry i przejrzeć wypisane różnice schematu ([opis](../docs/protocol.md#nowa-wersja-gry)). Potrzebne wymiany czytać przez `rocbot.protocol.har`. Porównać relacje i stan przed oraz po.
2. Odtworzyć format w syntetycznych testach, porównać bajty żądań offline. Przetestować także obcy budynek, płatną zmianę, utratę odpowiedzi, powtórzenie i restart.
3. Dopuścić konkretną wersję i operację tylko po wykazaniu zgodności. `VERSION` w protocol/schema.py wybiera schemat, a `VERSION` w providers/production.py dopuszcza zapisy i zmienia się osobno. Uaktualnić docs/contract.md, docs/protocol.md i rejestr braków. Symulacja nie zapisuje zamiaru ani zysku.
4. Sprawdzić Ruff, Pytest, Compose, cykl init.d na wyłączonych kontach. Podnieść VERSION i numer tylko w komentarzu `#ROC_VERSION=` w .env.example i lokalnym .env. Wiersza `ROC_VERSION=latest` nie zmieniać. Opisać zmiany i zaproponować commit. Bez automatycznej publikacji.

## Weryfikacja 0.2.0

- Wersja środowiska uruchomieniowego Python 3.15.3 w kontenerze. Ruff i formatowanie 28 plików. W obrazie verify przeszły 142 testy Pytest. Pip check nie zgłosił konfliktów.
- Test scripts/release.sh 0.2.0 na Docker Desktop z Bash przez WSL. Użyto lokalnej przejściówki do docker.exe w ignorowanej .venv, ponieważ dystrybucja Ubuntu nie miała aktywnej integracji z gniazdem Dockera. Osobny projekt testowy uruchomił wyłącznie wyłączone konta. Start, status, logs, restart, awaria konfiguracji, trwałość bazy i zachowanie po ręcznym stop przeszły. Nie instalowano usługi na VPS.
- Raport rocbot.har na dostarczonym zapisie pokazał 40 budynków, 34 wpisy produkcji, 25 jawnych sald i 45 technologii. W pierwszym odczycie 4 z 17 pracowników było wolnych. Po zleceniu u rzemieślnika w WorkersPush wolny był 1. Stan przydziałów z opisu sprawdza osobny test syntetyczny.
- Odtworzono dodatkowo cykle Runner z bazą w pamięci, HTTPX MockTransport, sztucznym logowaniem i zegarem nagrania. Po kolejnych odbiorach trzech grup nie pozostały nierozliczone operacje. Z czterech kwalifikujących się farm użytkownik uzupełnił trzy. Przy pełnej liście algorytm wybrał też farmę bez zarejestrowanej odpowiedzi. Porównanie całej sekwencji ograniczono więc do trzech nagranych farm i ich pracowników. Dla każdej z nich potwierdzono ofertę, żądanie oraz rozliczenie. Kolejność doboru może różnić się od kliknięć gracza.
- Kolejne odczyty w teście składały się z pierwszego startup i zmian z odpowiedzi. To test offline. Nie dowodzi, że kolejny startup w tej samej sesji na serwerze zwróci pełny stan. Zmiana wersji automatycznie blokuje dostawcę zapisów.
