# Protokół klienta 1.153.0

Opis powstał z publicznego klienta WebGL gry i trzech własnych nagrań HAR. Nazwy, numery i typy pól pochodzą wprost z klienta. Zachowanie serwera znamy tylko z nagrań i z tego, jak klient obsługuje odpowiedzi. Listę zapisów dozwolonych dla bota zawiera [kontrakt](contract.md).

| Plik | Zawartość |
|---|---|
| [protocol/1.153.0](protocol/1.153.0) | 93 pliki .proto w układzie katalogów z gry |
| [endpoints.md](protocol/1.153.0/endpoints.md) | 263 adresy z typem żądania i odpowiedzi. W nagraniach występuje 30 z nich |
| [schema-1.153.0.json](../src/rocbot/protocol/schema-1.153.0.json) | Ten sam schemat w postaci dla dekodera |
| [names.py](../src/rocbot/protocol/names.py) | Numery pól i wartości list, których używa bot |

Wszystkie 3383 pola porównano ze stałymi `FieldNumber` w kodzie klienta. Zapisane pliki .proto skompilowano przez protoc 37.1 i dla każdego z nich otrzymano opis identyczny z zawartym w grze.

## Uruchomienie gry

1. `GET /` na eu0. Bez sesji portalu serwer przekierowuje do logowania. Z sesją zwraca stronę z wersją klienta.
2. `POST /core/api/account/play` na eu0. Odpowiedź JSON zawiera `sessionId`, `worldId` i adres serwera świata, na przykład eu2.
3. Na serwerze świata kolejno `GET /core/api/crm/contents`, `POST /game/loca`, `POST /game/gamedesign`, `POST /game/startup` i `POST /core/api/payment/products`.
4. Połączenie z gniazdem. Adres i token są w `SocketLoginResponse` w odpowiedzi startup.

Teksty (`loca`) i katalog (`gamedesign`) przeglądarka trzyma w IndexedDB. Klient wysyła sumę kontrolną posiadanej wersji i przy zgodności dostaje krótką odpowiedź bez treści. Dlatego zwykłe nagranie nie zawiera katalogu. Pełny katalog ma około 18,5 MB.

## Żądania

Treść to jedna wiadomość protobuf z typem podanym w endpoints.md, bez koperty. Klient dołącza nagłówki `X-AUTH-TOKEN` (wartość `sessionId`), `X-ClientVersion`, `X-Request-Id`, `X-OS`, `X-Platform` i `X-AppStore`. Odpowiedzi mają `X-Trace-Id`.

Klient wysyła żądania pojedynczo, w kolejności. Czeka na odpowiedź do 300 s. Po błędzie połączenia lub przekroczeniu tego czasu ponawia to samo żądanie do 3 razy z tym samym `X-Request-Id`. Serwer może więc rozpoznawać powtórzenia po tym numerze, ale nie mamy na to dowodu. Bot nie ponawia zapisów.

proto3 pomija wartości domyślne. Brak pola oznacza zero, pusty napis, fałsz albo pierwszą wartość listy, a nie brak informacji.

## Odpowiedzi i odmowy

Każda odpowiedź `/game/*` to `WrappedResponse`. Lista `content` zawiera dowolną liczbę wiadomości opakowanych w `Any`, w tym aktualizacje niezwiązane bezpośrednio z żądaniem. Klient przekazuje każdą z nich do obsługi według typu.

Klient rozpoznaje odmowę gry po niezerowym `errorType`, a statusu HTTP przy tym nie sprawdza. Na VPS odmowa odczytu z kodem 555876709 przyszła ze statusem 202. Lista `SoftErrorType` w [gamedesign-enums.proto](protocol/1.153.0/gamedesign-enums.proto) ma 69 kodów. Sześć z nich ma w kliencie osobną obsługę. Przy pozostałych klient pokazuje tekst z pola `clientMessage` i gra toczy się dalej, a gdy pole jest puste, wyświetla ogólny komunikat z przeładowaniem. Nagrania nie zawierają żadnej odmowy, więc zachowanie serwera przy zapisach czeka na potwierdzenie.

| Kod | Nazwa | Klient | RoCBot |
|---:|---|---|---|
| 555876709 | REQUEST_SESSION_EXPIRED | Okno wygasłej sesji | Nowe logowanie po `wznowienie_sesji_po`. Zapis nie został wykonany, po świeżym odczycie bot może zaplanować go od nowa, najwyżej dwa razy z rzędu |
| 1619735240 | REQUEST_CLIENT_OUT_OF_DATE | Przeładowanie do nowej wersji | Nowe logowanie z numerem nowej wersji. Zlecenia ruszają, gdy porównanie formatu nie wykaże istotnych zmian |
| 1890651362 | REQUEST_CONCURRENCY_TIMEOUT | Tekst serwera albo ogólny komunikat | Odroczenie. Zapis nie został wykonany, bot może zaplanować go od nowa |
| 1344618096 | PRODUCTION_NO_FREE_PRODUCTION_SLOT | Tekst serwera albo ogólny komunikat | Zlecenie odrzucone, konto pracuje dalej |
| 52884052 | GENERAL_UNKNOWN | Tekst serwera albo ogólny komunikat | Odroczenie. Zapis rozliczany jak po [utracie odpowiedzi](contract.md#utrata-odpowiedzi) |
| pozostałe | | Tekst serwera, ogólny komunikat lub obsługa wydarzenia | Zapis odrzucony, zlecenie wraca po 6 godzinach. Pauza dopiero po 10 odmowach na dobę |
| 0 lub brak | NONE | | Odroczenie. Zapis rozliczany jak po utracie odpowiedzi |

Odmowa `startup` z kodem spoza tabeli zatrzymuje konto. Odmowa `gamedesign` lub `trading/slots` nie zatrzymuje go, bot pracuje wtedy bez katalogu albo bez listy ofert.

| HTTP | Klient | RoCBot |
|---:|---|---|
| 401 | Brak uwierzytelnienia, przeładowanie | Jak REQUEST_SESSION_EXPIRED. Przy logowaniu w portalu pauza |
| 403 | Brak uwierzytelnienia, przeładowanie | Pauza z powodu blokady dostępu |
| 417 | Okno wygasłej sesji | Jak REQUEST_SESSION_EXPIRED |
| 400 | Pomija błąd | Zapis jak przy odmowie, odczyt: pauza |
| 404 | Ogólny komunikat błędu | Zapis jak przy odmowie, odczyt: pauza |
| 429 | Ogólny komunikat błędu | Odroczenie z Retry-After. Zapis nie został wykonany, bot może zaplanować go od nowa |
| 502, 503 | Przerwa techniczna | Odroczenie z Retry-After, zapis jak po utracie odpowiedzi |
| 500, 504 | Ogólny komunikat błędu | Odroczenie, zapis jak po utracie odpowiedzi |
| 408, brak odpowiedzi | Wyczerpane próby połączenia | Odroczenie, zapis jak po utracie odpowiedzi |

**Wygaśnięcie i przejęcie sesji wyglądają tak samo.** Klient ma jedno okno `SessionExpiredPopup` dla HTTP 417 i kodu 555876709. Protokół nie rozróżnia sesji, która wygasła, od zamkniętej logowaniem na innym urządzeniu. Dlatego bot w obu przypadkach odczekuje `wznowienie_sesji_po`.

## Znaczenie danych

Reguły pochodzą z kodu klienta. Wartości liczbowe pochodzą z nagrań i mogą się zmieniać z kontem lub epoką.

- **Kolejność.** Jedna odpowiedź może zawierać kilka wiadomości tego samego typu. Klient stosuje je po kolei, więc obowiązuje ostatnia. Wiadomości różnych typów najpierw porządkuje według zależności między nimi.
- **Pracownicy.** WorkersPush to pełna lista osób jednego miasta (`city_id`), a nie sama zmiana. Klient zapamiętuje ostatnią i po obsłużeniu wszystkich żądań poprawia nią stan miasta, więc ma ona pierwszeństwo przed CityDTO. W `nowe2.har` CityDTO podaje 3 wolnych pracowników, a WorkersPush z tej samej odpowiedzi 8. Osoba jest wolna, gdy nie ma `location` ani `release_at`.
- **Salda.** InventoryDTO i InventoryUpdateDTO podają saldo po zmianie. Wpis bez `amount` oznacza zero.
- **Zasoby odnawialne.** `research_points` rosną co godzinę do 10, `treasure_hunt_attempt` co 90 minut do 4, `attack_attempt` co 2 godziny do 5, a `wonder_help_actions` raz dziennie do 5. Wzrost salda między odczytami nie musi więc być nagrodą.
- **Produkcja.** O gotowości mówi `is_complete`. Pusty `started_at` oznacza wpis czekający w kolejce. Wpis z `source` równym CUSTOMIZATION to dodatkowa produkcja dekoracji. Trwa 24 godziny i nie zajmuje miejsca w kolejce budynku.
- **Szkolenie.** Żądanie nie podaje liczby jednostek, serwer sam uzupełnia oddziały. `duration` to czas pełnego oddziału. Rzeczywisty czas to `duration × amount / pełny oddział`, zaokrąglony w górę. Jeden łucznik z ośmiu był gotowy po 38 s przy `duration` równym 300.
- **Bonus dzienny.** Dzień bonusu zmienia się `reset_time_in_seconds` po północy UTC. W nagraniach to 12:00 UTC, czyli 13:00 w Polsce zimą i 14:00 latem. Nie są to 24 godziny od ostatniego odbioru.
- **Bitwa.** Przebieg liczy klient. Wynik i straty wysyła w `CompleteBattleWaveRequest`, a serwer odpowiada samym potwierdzeniem.
- **Incydent.** Nierozpoczęty (SPAWNED) znika w kliencie o `despawn_at_override`, a bez tego pola po czasie `available_duration` z katalogu, liczonym od `spawned_at`. Rozpoczęty i ukończony nie wygasają.
- **Ceny.** Koszt w katalogu to ujemna zmiana zasobu, na przykład w `resource_changes_on_start`.

## Gniazdo

Połączenie używa STOMP. Adres i token podaje `SocketLoginResponse`, w nagraniach jest to `wss://eu2-chat.riseofcultures.com/ws/stomp`. Token trafia do nagłówka `passcode` ramki CONNECT. Klient subskrybuje jedną kolejkę `/queue/`. Po zerwaniu połączenia podaje w `X-SocketServer-ResumeFrom` ostatni znany `X-SocketServer-ResumeId`, żeby odebrać zaległe ramki.

| `X-SocketServer-Plugin` | Treść |
|---|---|
| `events` | JSON `{"type": "SocketPush", "serialized": "…"}`. Pole `serialized` to bajty `WrappedResponse` zapisane jako tekst ISO-8859-1. Wiadomości obsługuje ten sam kod co przy odpowiedziach HTTP, ale bez sprawdzania `errorType` i bez porządkowania |
| `chat` | Rozmowy. Rodzaj ramki podaje `X-SocketServer-Method`, na przykład `send`, `who` albo `user-joined` |
| `chat/rpc` | Zapytania z `X-Correlation: 1`, na przykład `get-history` |
| `chat/markasread` | Znacznik przeczytania |

Temat czatu sojuszu ma postać `alliance-<numer>`. Opis pochodzi z kodu klienta, a `pelne1.har` potwierdził kolejność CONNECT, SUBSCRIBE, zdarzenia `events` i `get-history`. Bot się z nim nie łączy.

## Odczyt nagrania

Dekoder działa lokalnie i nie łączy się z grą. Tokeny są zawsze ukryte, a z adresów URL znika zapytanie, bo portal przekazuje w nim token logowania. Nicki, numery graczy i nazwy sojuszy zastępują stałe oznaczenia, na przykład `<ukryto-3>`. Odpowiedzi portalu w JSON nie mają schematu, więc widać w nich tylko napisy ze znanych pól technicznych. Z czatu zostaje sam rodzaj ramki.

```bash
PYTHONPATH=src python -m rocbot.protocol.har nagranie.har
PYTHONPATH=src python -m rocbot.protocol.har nagranie.har --wpis 39
PYTHONPATH=src python -m rocbot.protocol.har nagranie.har -o wynik.json
```

Pierwsze polecenie wypisuje listę wymian, drugie pełną treść jednej z nich, trzecie zapisuje całość. Opcje `--wpis` i `-o` można połączyć. `--nazwy` pokazuje nicki, nazwy sojuszy, komunikaty serwera i pozostałe napisy z portalu. Wynik nadal opisuje konto, więc nie dodawaj go do repozytorium.

Wpis, którego nie da się odczytać, ma oznaczenie `decode_failed`. Oznaczenie `no_content` mówi, że przeglądarka nie zapisała treści odpowiedzi. Oznaczenie `damaged` mówi, że przeglądarka zapisała dane binarne jako tekst i zgubiła część bajtów. Liczbę wpisów `no_content` i `damaged` dekoder podaje na końcu.

Dekoder wybiera schemat według wersji klienta zapisanej w nagraniu. Jeśli go nie ma, używa ostatniego znanego. Pole, wartość listy albo adres poza schematem trafia do zestawienia na końcu, co zwykle oznacza nową wersję gry. Takie pole ma w wyniku klucz `?numer`.

## Nowa wersja gry

1. Nagraj ładowanie gry według instrukcji poniżej.
2. Uruchom `PYTHONPATH=src python -m rocbot.protocol.extract nagranie.har`. Skrypt pobierze z publicznego CDN dwa pliki klienta (około 150 MB) do `var/client`, zapisze nowe pliki .proto, schemat i `names.py` oraz wypisze różnice względem poprzedniej wersji.
3. Sprawdź różnice w wiadomościach używanych przez bota. Zmień `VERSION` w [schema.py](../src/rocbot/protocol/schema.py) i uruchom testy.
4. `VERSION` w [production.py](../src/rocbot/providers/production.py) zmień osobno, dopiero po potwierdzeniu zapisów. Do tego czasu bot sam porównuje format przez `rocbot.protocol.check`. Zgodna wersja pracuje dalej. Przy istotnych zmianach zlecenia są wstrzymane, a log podaje zmienione typy i operacje.

Po dopisaniu w kodzie bota importu nowej wiadomości uruchom `python -m rocbot.protocol.extract` bez argumentów. Odświeży to `names.py` z zapisanego schematu. Zgodność pilnuje test.

Odczyt opiera się na metadanych Unity w wersji 31. Jeżeli wydawca zmieni format albo je zaszyfruje, skrypt przerwie pracę z opisem przyczyny.

## Jak nagrać HAR

Zwykłe odświeżenie strony pomija katalog i gniazdo. Pełne nagranie wymaga wyczyszczenia pamięci gry przed startem.

Użyj **Chrome**. Nagranie z Edge 149 miało uszkodzone prawie wszystkie odpowiedzi binarne.

1. Zatrzymaj bota poleceniem `/etc/init.d/roc stop`. Dwie sesje jednego konta przerywają się nawzajem.
2. Zaloguj się do gry z zamkniętymi narzędziami deweloperskimi. Logowanie przy otwartej karcie Network zapisuje hasło w pliku jawnym tekstem, także w wersji sanitized.
3. W tej samej karcie otwórz `https://eu0.riseofcultures.com/robots.txt`. Gra przestanie działać, ale zostaniesz w jej domenie.
4. Otwórz narzędzia deweloperskie (F12). Na karcie Application, w sekcji Storage, zostaw zaznaczone tylko IndexedDB. Odznacz Cookies i kliknij Clear site data.
5. Na karcie Network **wyłącz** Preserve log i Disable cache. Wybierz filtr All.
6. Wejdź na `https://eu0.riseofcultures.com/` i poczekaj na miasto. Na liście powinien być wpis `stomp`. Od razu kliknij wiersz `gamedesign` (POST) i kartę Response, zanim grafika gry wyprze go z pamięci przeglądarki. Powinna się pojawić treść, a nie „Failed to load response data”.
7. Wykonaj badane czynności w odstępach około 10 s.
8. **Bez odświeżania strony** wybierz Export HAR (sanitized) i zapisz `pelne.har`.
9. Żeby zapisać stan po zmianach, wyczyść listę Network, odśwież stronę, poczekaj na miasto i wyeksportuj drugi plik, na przykład `pelne2.har`.
10. Zamknij kartę z grą i uruchom bota poleceniem `/etc/init.d/roc start`.

Jeśli w kroku 6 pojawi się ekran logowania, **zamknij narzędzia deweloperskie**, zaloguj się i zacznij od kroku 3.

Odświeżenie strony usuwa w Chrome treść wszystkich wcześniejszych odpowiedzi. W pliku zostają wtedy same adresy, także przy włączonym Preserve log. Pojedyncza odpowiedź może mieć do 20 MB, a katalog ma już 18,5 MB, dlatego warto go sprawdzić w kroku 6.

Nagranie zawiera `x-auth-token` czynnej sesji, także w wersji sanitized. Nie wysyłaj go nikomu i nie dodawaj do repozytorium.

## Granice

- Adresy z członem `cheat` to narzędzia deweloperskie wydawcy. Są w spisie, bo są w kliencie. Bot ich nie wywołuje.
- Podpisu w `FinishBattleRequest.signature` nie analizowano i nie należy go odtwarzać.
- Sama znajomość formatu nie wystarcza do dodania zapisu. Potrzebne jest nagranie operacji, odpowiedzi i stanu po ponownym odczycie.
