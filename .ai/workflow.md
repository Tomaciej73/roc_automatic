# Praca nad RoCBot 0.3.1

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

1. Sprawdzić stan Git, wersję, rozmiar i kompletność lokalnego HAR. Przeczytać wyłącznie potrzebne odpowiedzi i typy operacji. Porównać liczbę DTO, typy wire, relacje i stan przed oraz po.
2. Odtworzyć format w syntetycznych testach, porównać bajty żądań offline. Przetestować także obcy budynek, płatną zmianę, utratę odpowiedzi, powtórzenie i restart.
3. Dopuścić konkretną wersję i operację tylko po wykazaniu zgodności. Uaktualnić docs/contract.md i rejestr braków. Symulacja nie zapisuje zamiaru ani zysku.
4. Sprawdzić Ruff, Pytest, Compose, cykl init.d na wyłączonych kontach. Podnieść VERSION i ROC_VERSION w przykładzie oraz lokalnym .env. Opisać zmiany i zaproponować commit. Bez automatycznej publikacji.

## Weryfikacja 0.2.0

- Wersja środowiska uruchomieniowego Python 3.15.3 w kontenerze. Ruff i formatowanie 28 plików. W obrazie verify przeszły 142 testy Pytest. Pip check nie zgłosił konfliktów.
- Test scripts/release.sh 0.2.0 na Docker Desktop z Bash przez WSL. Użyto lokalnej przejściówki do docker.exe w ignorowanej .venv, ponieważ dystrybucja Ubuntu nie miała aktywnej integracji z gniazdem Dockera. Osobny projekt testowy uruchomił wyłącznie wyłączone konta. Start, status, logs, restart, awaria konfiguracji, trwałość bazy i zachowanie po ręcznym stop przeszły. Nie instalowano usługi na VPS.
- Raport rocbot.har na dostarczonym zapisie pokazał 40 budynków, 34 wpisy produkcji, 25 jawnych sald i 45 technologii. W pierwszym odczycie 4 z 17 pracowników było wolnych. Po zleceniu u rzemieślnika w WorkersPush wolny był 1. Stan przydziałów z opisu sprawdza osobny test syntetyczny.
- Odtworzono dodatkowo cykle Runner z bazą w pamięci, HTTPX MockTransport, sztucznym logowaniem i zegarem nagrania. Po kolejnych odbiorach trzech grup nie pozostały nierozliczone operacje. Z czterech kwalifikujących się farm użytkownik uzupełnił trzy. Przy pełnej liście algorytm wybrał też farmę bez zarejestrowanej odpowiedzi. Porównanie całej sekwencji ograniczono więc do trzech nagranych farm i ich pracowników. Dla każdej z nich potwierdzono ofertę, żądanie oraz rozliczenie. Kolejność doboru może różnić się od kliknięć gracza.
- Kolejne odczyty w teście składały się z pierwszego startup i zmian z odpowiedzi. To test offline. Nie dowodzi, że kolejny startup w tej samej sesji na serwerze zwróci pełny stan. Zmiana wersji automatycznie blokuje dostawcę zapisów.
