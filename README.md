# RoCBot 0.5.0

Usługa dla Debiana prowadzi osobne sesje kont Rise of Cultures, synchronizuje stan przez HTTPX, planuje pracę w APScheduler i zapisuje wyniki w SQLite WAL. Działa bez przeglądarki, panelu WWW i konsoli interaktywnej.

**Domyślnie wszystkie konta są wyłączone.** Po włączeniu konto loguje się również w trybie obserwacji i symulacji. Może to zakończyć sesję telefonu. Używaj usługi wyłącznie w zakresie posiadanej zgody. Nie kopiuj tokenów z HAR.

Dostawca EU odczytuje stan miasta. W stolicy na kliencie 1.153.0 może też odbierać wybrane zasoby, uzupełniać kolejki i uruchomić potwierdzony wariant pustej farmy domowej. Od wersji 0.5.0 osobne ustawienia pozwalają odebrać zapłatę za zaakceptowaną sprzedaż, gotowe oddziały oraz ukończone ulepszenie koszar piechoty. Logi z VPS potwierdzają odczyt w wersji 0.3.1. Zapisy sprawdzono lokalnie na HAR i przez HTTPX MockTransport. Zobacz [kontrakt z mapą pól i brakującymi danymi](docs/contract.md), [historię zmian](CHANGELOG.md) oraz [listę dalszych prac](.ai/todo.md).

## Co odświeża bot

Po każdym logowaniu bot pobiera stan konta, katalog budynków, a na obsługiwanej wersji klienta także liczbę miejsc handlowych. Dzieje się to również przy wyłączonych modułach. Nie trzeba ustawiać `moduły = ALL`. Ta opcja włącza zadania i w trybie wykonania może zezwolić na zmiany w grze.

Każdy cykl ponownie pobiera `startup`. Z odpowiedzi odczytuje m.in. aktualne salda, stan pracowników, przydziały, budynki, ich poziomy, skórki, kulturę, pojemność i wpisy kolejek, czasy produkcji, badania, zadania oraz incydenty. Katalog budynków obowiązuje w obrębie sesji. Po zmianie budynku stosowana jest definicja odpowiadająca jego aktualnej nazwie. Brak danych nie jest uzupełniany na potrzeby decyzji ze starej sesji. Przy włączonej diagnostyce log pokazuje m.in. zmianę liczby pracowników i liczbę budynków ze zmianą poziomu.

## Możliwości modułów

| Moduł w ACC.ini | Dostawca EU | Dodatkowe reguły testowane lokalnie |
|---|---|---|
| Sesje i synchronizacja | Logowanie, wybór świata z odpowiedzi, wznowienie po 401, pauza po konflikcie, odczyt miasta, magazynu i wybranych DTO | Retry-After, utrata sieci, restart i separacja kont |
| statystyki | Salda, liczba budynków, wielkość kolejki i statystyki zweryfikowanych przyrostów za 1 h, 24 h i łącznie | Wyniki walk z potwierdzeń syntetycznych |
| pracownicy | Liczba wolnych i zajętych, przydziały i prognozy zwolnienia | Rezerwa i rozdzielenie dostępnych pracowników na oferty |
| zbieranie zasobów | Wybrane domy, farmy i iron_pendant, bez ratusza i specjalnych produkcji | Weryfikacja odpowiedzi oraz rozliczenie po restarcie |
| produkcja | Znana receptura farmy domowej od pustej kolejki do trzeciej pozycji, wiejskiej z 2 do 3. Czas, obsada i pojemność z aktualnego odczytu | Ranking według czasu, wag, kosztów i wydajności. Plony z konfiguracji są orientacyjne |
| incydenty | Zdarzenia własnego miasta, przydzieleni pracownicy i wolna załoga po rezerwie | Brak przydziału i rozwiązywania |
| budowa i ulepszenia | Odczyt budynków, ekspansji i terminów oraz opcjonalny odbiór ukończonego ulepszenia koszar piechoty | Sprawdzenie miejsca, wymagań, rezerw i kolejności |
| badania | Kody stanów i wkłady | Wybór propozycji i rezerwy |
| szkolenie wojska | Kolejki koszar, obsada i opcjonalny odbiór gotowych oddziałów | Limity i uzupełnianie według stanu i szkolenia |
| bitwy | Regiony kampanii, dowódcy i wybrane terminy | Sprawdzanie prób, dowódcy i limitu strat dla czterech rodzajów walk |
| sojusz | Typ miasta i lista produkcji | Limity wkładu oraz wybór oferty |
| handel | Wolne miejsca, zakończone sprzedaże i opcjonalny odbiór zapłaty | Wycena nadwyżek i deficytów, limity ofert |
| nagrody | Stan zadań i codziennego bonusu | Filtr darmowych propozycji i termin ważności |
| kody bonusowe | Brak zapisu EU | Lista użytkownika, historia, odrzucanie powtórzeń i kodów wygasłych |
| optymalizacja miasta | Lokalne wskazówki po polsku, jeśli są dostępne definicje | Ruch, obrót, zamiana, zasięg statyczny, progi premii i ochrona wybranych pól. Bez zmian w grze |

Reguły lokalne wymagają propozycji z danymi technicznymi. Symulacja na koncie nie tworzy brakujących ofert. Testowego dostawcy nie można wybrać w konfiguracji.

## Uruchamianie bezpośrednio przez Docker Compose

W istniejącym klonie z przygotowanymi katalogami, ACC.ini i plikiem sekretów sprawdź, czy ROC_VERSION w lokalnym .env odpowiada plikowi VERSION. Polecenia uruchom w katalogu projektu.

```bash
docker compose config -q
docker compose up -d
docker compose ps
docker compose logs --tail 100 roc
```

Ustawienie `pull_policy: build` kieruje Compose do lokalnego Dockerfile przy każdym `up`. Warstwy mogą pochodzić z pamięci podręcznej. Nazwa `rocbot:${ROC_VERSION}` to lokalny tag. Budowanie może wymagać pobrania obrazu bazowego Pythona i zależności. Samo `docker compose build` buduje obraz bez uruchamiania usługi.

### Aktualizacja w istniejącym klonie z init.d

Zachowaj kopię prywatnych plików i danych według instrukcji poniżej. Przed pierwszym uruchomieniem 0.5.0 sprawdź `tryb` w ACC.ini. Dawne `moduły = ALL` jest teraz prawidłowe i może uruchomić wcześniej pomijane konto.

```bash
cd /opt/roc_automatic
git pull --ff-only
sed -i "s/^ROC_VERSION=.*/ROC_VERSION=$(cat VERSION)/" .env
/etc/init.d/roc restart
/etc/init.d/roc status
docker compose logs --no-log-prefix --tail 100 -f roc
```

W instalacji wskazującej ten klon skrypt w /etc/init.d korzysta z aktualnego scripts/roc. Polecenia start i restart używają VERSION. Przy różnicy w .env wyświetlają ostrzeżenie i stosują wersję projektu dla tego wywołania. Ręczne polecenia Compose nadal korzystają z lokalnego .env. Gdy brakuje obrazu, init.d buduje go lokalnie. Jeśli kod zmienił się pod tym samym tagiem, wykonaj `docker compose build roc` przed restartem.

Przed wymianą kontenera init.d sprawdza pliki, Compose i konfigurację kont. Błąd budowy lub brak jakiegokolwiek poprawnego konta przy błędnej konfiguracji przerywa start przed wymianą. Przy częściowym błędzie pozostałe poprawne konta mogą działać. Konfiguracja ze wszystkimi kontami celowo wyłączonymi jest poprawna. Po rozpoczęciu wymiany kontenera nie ma automatycznego powrotu do wcześniejszego obrazu.

## Instalacja na Debianie

Wymagany jest Docker Engine z BuildKit, wtyczka Docker Compose obsługująca `up --wait`, Bash, coreutils, util-linux, git i update-rc.d. Python 3.15 jest instalowany w obrazie. Wykonaj [instrukcję dla Debiana](https://docs.docker.com/engine/install/debian/) i sprawdź działanie Dockera. Następne polecenia wykonaj jako administrator z katalogu zawierającego tę wersję kodu.

```bash
docker info
docker compose version
cp -n .env.example .env
./scripts/install.sh /opt/rocbot
cd /opt/rocbot
```

Ścieżka docelowa jest argumentem. Bez niego instalator używa bieżącego projektu. Skrypt tworzy brakujące pliki, sprawdza konfigurację, uruchamia testy wydania, buduje obraz i rejestruje usługę. Nie uruchamia kont. Katalog instalacji i skrypty powinny być zapisywalne tylko przez administratora. Instalacja do osobnego katalogu zachowuje istniejące pliki docelowe. Sekrety uzupełnij w katalogu docelowym.

1. W ACC.ini zmień `użytkownik` i `świat` na wartości konta. Świat to identyfikator worldId. Host jest odczytywany z odpowiedzi. Niezgodność zatrzyma konto.
2. Ustaw `klucz_hasła` i w odpowiadającym mu polu lokalnego JSON wprowadź hasło. Domyślna ścieżka to `secrets/passwords.json`. Przykładowy kształt pliku to `{"pierwsze":"","drugie":""}`. Puste hasła są odrzucane. Compose montuje plik jako Docker Secret tylko do odczytu. Instalator nadaje mu uprawnienia 0640 oraz grupę usługi. Jeśli edytor podmienił plik, przywróć prawa i zrestartuj usługę.
3. Zacznij od `tryb = obserwacja` i `włączone = tak` w wybranej sekcji. Po sprawdzeniu świata, wersji i logów możesz przejść do symulacji. Każde konto musi mieć odrębny login i alias bez danych prywatnych.

```bash
/etc/init.d/roc start
/etc/init.d/roc status
/etc/init.d/roc logs
/etc/init.d/roc restart
/etc/init.d/roc stop
```

Polecenie logs śledzi plik. Ctrl+C kończy podgląd. Status pokazuje stan kontenera, aliasy, stan kont, przyczynę przerwy, ostatnią synchronizację, następny termin i liczbę nierozliczonych operacji. Kod 0 dotyczy zdrowia procesu, nawet gdy część kont jest wstrzymana. Kod 1 oznacza inicjalizację lub awarię, 3 zatrzymanie, 4 niedostępny Docker. Kod 6 podczas startu oznacza problem z konfiguracją. Jeżeli wszystkie konta odpadną przez błędy konfiguracji, uruchomiony bezpośrednio proces przestaje potwierdzać gotowość.

Docker stosuje unless-stopped. Ręczne stop tworzy .manual-stop, uwzględniane podczas rozruchu. Jawny start lub restart usuwa znacznik po udanym uruchomieniu. SIGTERM zamyka harmonogram i klientów HTTP. Po starcie odtwarzane są terminy oraz pauzy, bez zapisywania haseł i sesji w bazie.

## ACC.ini

[Pełny przykład](ACC.example.ini) używa UTF-8. Sekcja ogólna ustawia domyślne czasy i diagnostykę. Ustawienia konta mają pierwszeństwo. Prywatny ACC.ini pozostaje poza Git. Aktualizacja klonu nie nadpisuje go.

Wybierz przełączniki `moduł_… = TAK` lub `NIE` w sekcji konta. Bez listy `moduły` bot bierze włączone przełączniki w kolejności z pliku. Starszy format obsługuje nazwy oddzielone przecinkami, `moduły = ALL` i `moduły = wszystkie`. Przełączniki mogą nadpisać taką listę. Pusta lista bez włączonych przełączników oznacza samą synchronizację. Gdy nie ma listy ani przełączników, domyślnie działają statystyki. Skróty `walki`, `bonusy`, `incydenty` i `zakupy` odpowiadają modułom bitew, kodów, incydentów i ustawieniu zgody na symulację zakupów.

Poniższy fragment w sekcji konta pozwala sprawdzić propozycje EU bez wysyłania zmian.

```ini
dostawca = eu_potwierdzone
miasto = Stolica
tryb = symulacja
moduł_statystyki = TAK
moduł_pracownicy = TAK
moduł_zbieranie_zasobów = TAK
moduł_produkcja = TAK
start_pustych_farm = TAK
priorytety_produkcji = food
czasy_produkcji =
wagi_produkcji = {"food":50,"coins":40,"goods":10}
```

Przy przełączniku TAK pominięcie klucza priorytetów daje `AUTO`. Wpis `priorytety_produkcji =` z pustą wartością wyłącza wybór. W starszej składni z samą listą modułów brak klucza także wyłącza wybór. Można jawnie wpisać `AUTO` lub listę dozwolonych celów. Limity, rezerwy i obsługa przez dostawcę nadal obowiązują.

Puste `czasy_produkcji` dopuszcza wszystkie obsługiwane czasy, w tym zmienione po ulepszeniu. Lista w minutach, np. `60, 120`, ogranicza wybór do dokładnie tych czasów w podanej kolejności.

Czynna farma korzysta z czasu i przydziału bieżącej receptury. Dla pustej farmy domowej bot porównuje czynne farmy bez skórek o tej samej nazwie budynku, poziomie i obsługiwanej recepturze. Przy braku wzorca lub rozbieżności parametrów pomija start. Po ulepszeniu zmieniającym identyfikator receptury potrzebne jest potwierdzenie jej obsługi. Przykładowo, jeśli bieżące zlecenie ma obsadę 4, a rezerwa wynosi 2, do rozpoczęcia drugiej farmy potrzeba 6 wolnych osób.

`plony_farmy_wiejskiej = {"6":{"2":300,"10":1215,"60":4800}}` podaje plon dla poziomu i czasu. To opcjonalne, ręczne porównanie w DEBUG. Nie wpływa na kolejność rzeczywistych zleceń. Dostępność receptury na serwerze wymaga osobnego potwierdzenia. Faktycznie zebrane ilości wynikają z potwierdzonych zmian salda.

### Odbiory dodane w 0.5.0

W każdej sekcji konta nowe zezwolenia domyślnie mają wartość NIE. Do sprawdzenia planu w symulacji użyj poniższych ustawień. Zmień istniejące wpisy, aby nie powielać kluczy.

```ini
dostawca = eu_potwierdzone
tryb = symulacja
diagnostyka = TAK
moduł_handel = TAK
odbieraj_sprzedaż = TAK
moduł_szkolenie_wojska = TAK
odbieraj_wojsko = TAK
moduł_budowa_i_ulepszenia = TAK
odbieraj_ulepszenia = TAK
```

Odbiór nie wymaga ustawiania priorytetów nowych zleceń, limitu zakupów ani zgody na klejnoty. Każdy odbiór wymaga osobnego zezwolenia i odpowiedniego modułu. Obsługiwane są rozliczone własne oferty, piechota z epoki brązu i minojskiej, kawaleria z epoki brązu oraz zakończone ulepszenie koszar piechoty z brązu do epoki minojskiej. Logi pokazują też terminy i obłożenie koszar.

Automatyczne kupowanie, anulowanie, rozpoczynanie szkolenia i budowy, rozwiązywanie incydentów oraz prowadzenie bitwy pozostają wyłączone. Szczegóły nagrania opisuje [kontrakt EU](docs/contract.md).

Samą konfigurację i obecność wpisu hasła można sprawdzić bez logowania do gry i bez otwierania SQLite. Walidator zwraca kod 6 przy błędzie dowolnego konta.

```bash
docker compose build roc
docker compose run --rm --no-deps --pull never -T roc python -m rocbot.check_config
```

| Ustawienia | Znaczenie |
|---|---|
| dostawca, tryb | eu_tylko_odczyt obsługuje odczyt. eu_potwierdzone wymaga stolicy i wersji 1.153.0. Obserwacja raportuje, symulacja sprawdza propozycje bez zapisu zamiaru, wykonanie zezwala wyłącznie na obsługiwane zmiany. Wymaga eu_potwierdzone |
| diagnostyka | tak włącza DEBUG dla danego konta. Wielkość liter nie ma znaczenia. Ustawienie konta ma pierwszeństwo przed ogólnym |
| alias_logów | Opcjonalna publiczna nazwa wyświetlana w obu dziennikach, konsoli i statusie. Domyślna nazwa pochodzi z nagłówka sekcji. Każde włączone konto musi mieć odrębną nazwę |
| minimalny_odstęp, odstęp_synchronizacji, limit_czasu, maksymalne_opóźnienie | W sekundach. Odpowiednio 10, 1800, 30 i 21600. Zdarzenie lub potrzeba potwierdzenia może przyspieszyć odczyt. Retry-After może wydłużyć przerwę |
| limit_logowań, wznowienie_sesji_po | Limit logowań w ciągu godziny, domyślnie 3. Ogranicza też kolejne nieudane cykle logowania. Po 401 domyślnie 1800 sekund przerwy. Wartość 0 wstrzymuje konto. W razie gry na telefonie warto użyć 0, gdyż sam 401 nie określa przyczyny |
| numer_wznowienia | Po usunięciu przyczyny trwałej pauzy zwiększ liczbę i zrestartuj usługę. Nie usuwa nierozliczonych operacji |
| odstęp_odbioru_monet | Domyślnie 7200 sekund od czasu naliczania. Jest to ustawienie użytkownika, bez informacji o minimalnym progu serwera |
| rezerwa_pracowników, pracownicy_budowy, pracownicy_wojska | Liczby chronione przed przydziałem innym zadaniom. Uzupełnienie czynnej farmy nie zajmuje nowych pracowników |
| rezerwy_zasobów, cele_zapasów, limity_wydatków | Obiekty JSON z ilościami według identyfikatorów zasobów. Brak limitu wydatków oznacza zero. Planowanie uwzględnia koszt wybranego badania i budowy, jeśli dostawca go przekazał |
| priorytety_produkcji, priorytety_budowy, priorytety_badań, priorytety_szkolenia, priorytety_bitew | Listy dozwolonych celów. Pusta lista wyłącza wybór. W produkcji kolejność rozstrzyga remis, a wagi nie narzucają procentowego podziału czasu |
| limity_strat | Osobne klucze pve, encounters, treasure, event. Brak klucza wyłącza tryb |
| kursy_handlu, limity_handlu, limity_sojuszu | Wartość względna jednostki, osobne limity create i accept na 24 h, maksymalne kwoty wkładu na propozycję |
| odbieraj_nagrody, kody_bonusowe | Przełącznik oraz lista własnych kodów. Brak automatycznego wyszukiwania |
| zarezerwowane_pola | Lista współrzędnych zajętych na potrzeby rozbudowy |
| zezwól_na_klejnoty, zezwól_na_zakupy | Tylko przy symulacji można dopuścić analizę płatnej propozycji. Brak obsługi płatnych operacji EU |

Przed wysłaniem zmiany baza zapisuje zamiar. Wstępny dowód z odpowiedzi zostaje w SQLite do ponownego odczytu. Po potwierdzeniu można od razu wybrać następną akcję. Przy utracie odpowiedzi system zachowuje zamiar i blokuje kolejne zmiany. Sprawdź konto i logi. Samo wznowienie nie potwierdzi operacji. Nie kasuj bazy w celu ponowienia. Zmiana nagłówka sekcji zachowuje wszystkie oczekujące operacje.

## Środowisko, diagnostyka i aktualizacja

Plik .env jest lokalny i ignorowany przez Git. [Wzór](.env.example) zawiera wszystkie wymagane klucze Compose. Używaj wpisów KEY=value bez spacji, cudzysłowów, podstawiania i komentarzy na końcu. Nie wpisuj haseł. Ścieżki względne liczone są od katalogu projektu.

| Zmienne | Zastosowanie |
|---|---|
| COMPOSE_PROJECT_NAME, ROC_VERSION | Nazwa instalacji i lokalny tag obrazu zgodny z VERSION |
| ROC_LOG_DIR, ROC_DATA_DIR | Katalogi na hoście. Domyślnie ./var/log i ./var/data. Przed zmianą katalogu danych zatrzymaj usługę i przenieś kompletną bazę |
| ROC_CONFIG, ROC_SECRETS | Ścieżki do ACC.ini i pliku Docker Secrets |
| ROC_UID, ROC_GID, ROC_MOUNT | Dedykowane identyfikatory procesu i punkt montowania w kontenerze |
| ROC_TZ, ROC_CONSOLE | Strefa IANA i format Docker Logs. Dostępne wartości to 1, color, debug, plain, json, 0 |
| ROC_LOG_BYTES, ROC_ARCHIVES, ROC_RETENTION_DAYS | Rotacja, liczba archiwów gzip i retencja w dniach |

### Jak bot rozpoznaje konto po aktualizacji lub przenosinach

Od wersji 0.3.1 bot szuka profilu po skrócie loginu (`użytkownik` bez rozróżniania wielkości liter), świecie i mieście. Przy pierwszym starcie automatycznie aktualizuje bazę. W diagnostyce wpis `[Baza] Odnaleziono zapisany profil` potwierdza dopasowanie. Jeśli spodziewasz się historii, a widzisz `Utworzono nowy profil w bazie`, sprawdź ścieżkę ROC_DATA_DIR i ustawienia profilu.

| Zmiana | Skutek |
|---|---|
| `[konto:pierwsze]` na `[konto:tomek]` lub zmiana `alias_logów` | Historia, terminy, limity, pauzy i nierozliczone operacje zostają przy koncie |
| Zmiana hasła lub nazwy `klucz_hasła` | Historia zostaje. Nazwa klucza musi odpowiadać wpisowi w pliku z hasłami. Bez prawidłowej wartości konto czeka na poprawę konfiguracji |
| Inny login, świat lub miasto | Osobny profil. Poprzedni pozostaje w bazie |
| Nowy VPS | Zatrzymaj poprzednią usługę i przenieś cały katalog ROC_DATA_DIR wraz z plikami SQLite, własny .env, ACC.ini i plik z hasłami. Sam klon Git nie zawiera historii. Sprawdź prawa dostępu do plików i uruchom tylko jedną instancję |

Gdy starsza wersja zapisała kilka historii dla tego samego profilu, bot wstrzymuje to konto przed logowaniem. Status i logi zgłoszą konflikt. Zachowaj kopie wszystkich historii do sprawdzenia nierozliczonych operacji. Pole `numer_wznowienia` nie rozstrzyga konfliktu.

### Które konto jest widoczne w logach

Nazwa wyświetlana pochodzi z pola `alias_logów` albo z nagłówka sekcji. W istniejącej sekcji, np. `[konto:pierwsze]`, możesz ustawić poniższe wartości.

```ini
alias_logów = tomek
diagnostyka = TAK
```

W ACC.ini pozostaw `świat = 2`. W konsoli i statusie zobaczysz `tomek@EU2`. Plik JSONL zachowuje oddzielne pola `account` i `world` oraz pełny czas z datą. Pole `message` zawiera krótki komunikat, a `details` zawiera wartości do filtrowania. Wpis `klucz_hasła` służy wyłącznie do odczytu hasła.

Przykładowy fragment konsoli dla jednego wolnego pracownika i szesnastu zajętych

```text
13:28:36  [DEBUG]  [tomek@EU2]  [Baza]       Odnaleziono zapisany profil
13:29:28  [DEBUG]  [tomek@EU2]  [Dane]       Zmiany od ostatniego odczytu: pracownicy 16 → 17, zmiany poziomu budynków 1, zmienione salda 2
13:29:28  [DEBUG]  [tomek@EU2]  [Dane]       Pracownicy: 1 wolny - 16 zajętych
13:29:28  [DEBUG]  [tomek@EU2]  [Dane]       Farma 1 domowa p.6: kolejka 0/3, wolni 1, potrzeba 4 + rezerwa 2
13:29:28  [DEBUG]  [tomek@EU2]  [Dane]       Farma 2 wiejska p.6: kolejka 3/3, gotowe 0, w toku 1, czeka 2, koniec o 13:36:11 · 3×60m, ~14400 szt.
```

Brak wiarygodnych danych daje komunikat z przyczyną. Liczba zero oznacza odczytany stan.

### Format i diagnostyka

- `ROC_CONSOLE=1` lub `color` wyświetla krótkie, kolorowe wiersze z poziomami DEBUG, INFO, WARNING, ERROR i CRITICAL.
- `ROC_CONSOLE=debug` ukrywa INFO w kolorowym widoku Dockera. Włącz też `diagnostyka = tak` w ACC.ini. Błędy i ostrzeżenia pozostają widoczne. Oba pliki zachowują INFO.
- `ROC_CONSOLE=plain` jest przydatne, gdy podgląd pokazuje kody ANSI jako tekst. `ROC_CONSOLE=json` zapisuje do strumieni kontenera po jednym obiekcie JSON w wierszu. `0` wyłącza kopię w konsoli.
- `var/log/roc.jsonl` zawiera zdarzenia procesu z czasem i strefą, poziomem, kanałem technical lub business, kontem, światem, modułem, operacją, wynikiem i szczegółami. Wartości liczbowe, logiczne i null zachowują swoje typy. Oba pliki mają osobną rotację i retencję. Uwzględnij miejsce na dwa zestawy archiwów.
- DEBUG pokazuje m.in. metodę i status HTTP, czasy, wersję klienta, serwer, wielkość odpowiedzi startowej, liczebność typów protobuf, wykryte grupy pracowników oraz kolejki farm. Numer farmy pochodzi z kolejności położenia w mieście. Czasy w `details.durations` są w sekundach, a `details.end` to czas uniksowy. Nazwa operacji `roster` oznacza analizę pracowników. Przy braku danych pole `details.reason` wskazuje przyczynę.

Po zmianie .env lub ACC.ini odtwórz kontener. Polecenia z jq są opcjonalne i dotyczą domyślnej ścieżki logów.

```bash
docker compose up -d --force-recreate
docker compose logs --no-log-prefix -f --tail 100 roc
tail -n 100 var/log/roc.jsonl
tail -n 500 var/log/roc.jsonl | jq -c 'select(.level=="DEBUG" and .account=="tomek")'
tail -n 500 var/log/roc.jsonl | jq 'select(.operation=="roster" or .operation=="queue")'
```

Domyślny plik tekstowy to `var/log/roc.log`. Poziomy to DIAGNOSTYKA, INFORMACJA, OSTRZEŻENIE, BŁĄD i BŁĄD KRYTYCZNY. Logi obejmują alias, świat, czynność, wynik, czasy, powody pominięcia i dane dotyczące danej operacji. Debugowanie nie wypisuje treści HTTP, haseł, cookies ani kodów bonusowych. Przed udostępnieniem sprawdź aliasy, identyfikatory i stan konta w logach. Surowy HAR, baza i kopie zapasowe mogą zawierać dane prywatne.

Przed aktualizacją wykonaj chronioną kopię .env, ACC.ini, sekretów i całego ROC_DATA_DIR. Na czas kopiowania plików bazy zatrzymaj usługę. Jeśli aktualizujesz starszy klon, zabezpiecz .env przed zmianą rewizji, ponieważ poprzednio był śledzony. Porównaj plik z .env.example, dodaj brakujące ustawienia i ustaw ROC_VERSION zgodnie z VERSION. Migracje SQLite są automatyczne. Przy powrocie do starego wydania przywróć bazę z kopii.

### Jak przygotować wyciąg z katalogu gry

Po pełnym logowaniu z `diagnostyka = TAK` następujące polecenie odczytuje z bieżącego roc.jsonl ostatni wyciąg ze statycznych definicji. Nie łączy się z grą. Przy wielu kontach wybiera ostatni wpis niezależnie od profilu.

```bash
docker compose exec -T roc python -m rocbot.catalog > katalog.json
```

Sprawdź wynik przed udostępnieniem. Wyciąg zawiera wybrane nazwy typów, pola liczbowe i strukturę definicji farm, koszar oraz incydentu ze skrzynią. Służy do weryfikacji kosztów i czasów. Pełny katalog może być niedostępny, jeśli serwer zwróci tylko odniesienie do wersji danych. Wtedy program zgłosi brak wyciągu.

## Testy i analiza nowego HAR

Na Linuxie z Dockerem, po utworzeniu .env, uruchom lokalne wydanie bez publikacji.

```bash
docker compose config -q
./scripts/release.sh "$(cat VERSION)"
```

Skrypt uruchamia Ruff i Pytest w obrazie, buduje obraz tymczasowy i sprawdza osobny projekt Compose z wyłączonymi kontami. Test obejmuje awarię konfiguracji, ponowne uruchomienie, trwałość danych, status i ręczny stop. Dla własnego pakietu certyfikatów można ustawić PIP_CA_FILE.

Do weryfikacji nagrania na hoście użyj Pythona 3.15 w środowisku z zależnościami z requirements.txt. Plik pozostaw poza repozytorium.

```bash
PYTHONPATH=src python -m rocbot.har /ścieżka/do/nagrania.har
```

Raport jest lokalny. Liczby zgodnych żądań opisują porównanie pól z nagraniem. Wynik nie poświadcza działania klienta na serwerze. [Procedura po aktualizacji gry](.ai/workflow.md) opisuje dalsze kroki.
