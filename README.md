# RoCBot 0.1.0-pre.2

Autonomiczna usługa dla Debiana. Jeden proces Python 3.15 prowadzi osobne sesje i harmonogramy kont, zapisuje dane w SQLite i loguje na hoście. Po konfiguracji wystarczy uruchomić usługę. Nie ma interaktywnej konsoli ani serwera WWW.

**Wersja wstępna obsługuje eksperymentalny odczyt danych w regionie europejskim i lokalną analizę miasta.** Adapter opiera się na kodzie [roc-city-planner](https://github.com/bbqhax42/roc-city-planner). Testy korzystają z MockGameProvider i HTTPX MockTransport. Integracja z działającym serwerem gry pozostaje niezweryfikowana. Włączenie konta oznacza próbę prawdziwego logowania. Może to zamknąć inną sesję gry. Autor plannera ostrzega przed ograniczeniami regulaminu. Używaj wyłącznie w granicach posiadanej zgody.

## Co RoCBot robi w grze

**RoCBot nie zmienia stanu gry.** W poprzedniej wersji komunikat `NOT_SUPPORTED` oznaczał brak obsługi funkcji. Teraz dziennik wyświetla `funkcja nieobsługiwana` i konkretny powód. Gdy dostawca nie obsługuje operacji, bot nie wysyła żądania do gry. Gdy nie ma danych o pracownikach lub progach kultury, pomija zależną analizę. Samo włączenie modułu w konfiguracji tego nie zmieni.

W kolumnie „Lokalnie i w testach” opisano funkcje sprawdzone na danych testowych. Nie oznacza to, że można wykonywać te czynności na własnym koncie.

| Funkcja lub nazwa modułu | Dostawca europejski | Lokalnie i w testach |
| --- | --- | --- |
| Logowanie, odczyt danych startowych, miasta i definicji | Odczyt na podstawie źródła, bez testu na serwerze gry | Testy HTTP, przekierowań, protobuf, limitów i błędów |
| `statystyki` | Liczba budynków, suma otrzymanej kultury, historia synchronizacji po poprawnym odczycie | Także sumy potwierdzonych zbiorów |
| `optymalizacja miasta` | Lokalne oszacowanie zamiany dwóch budynków o tych samych wymiarach. Bez przenoszenia budynków w grze | Test progów pełnej premii |
| `pracownicy` | Brak danych o pracownikach | Rezerwa i najbliższe zwolnienie pracowników |
| `zbieranie zasobów` | Brak obsługi | Produkcja gotowa do odbioru i potwierdzone zasoby |
| `produkcja` | Brak obsługi | Kolejność, koszty, zajętość i termin |
| `budowa i ulepszenia` | Brak obsługi | Budowa i ulepszenia, poziomy, limity |
| `badania` | Brak obsługi | Wybór według priorytetu |
| `szkolenie wojska` | Brak obsługi | Typ i liczba jednostek, koszty, termin |
| `bitwy` | Brak obsługi | Wybór bitwy PvE, wynik, straty i nagrody |
| `nagrody` | Brak obsługi | Wybór darmowej nagrody |
| `kody bonusowe` | Brak obsługi | Lista użytkownika, deduplikacja, wygaśnięcie i wcześniejsze użycie |
| Zakupy, klejnoty, automatyczne zgadywanie kodów | Zabronione | Polityka odrzuca takie działania |

Nie ma zweryfikowanego źródła automatycznego importu kodów. Konfiguracja pozwala wprowadzić własną listę. Brakujące dane o zasobach, pracownikach i produkcjach pozostają nieznane. Dostawcy testowego nie można wybrać w ACC.ini. [Opis analizy i kontraktu](docs/contract.md) wskazuje pola, ograniczenia i źródłową rewizję.

## Instalacja na Debianie

Zalecany jest Debian 13 z systemowym Docker Engine, BuildKit i Compose v2 obsługującym `up --wait`. Potrzebne są też Bash, coreutils, util-linux, git i update-rc.d. Python działa w obrazie. Polecenia poniżej zakładają powłokę administratora i zaufany katalog źródłowy.

1. Zainstaluj Docker Engine zgodnie z [instrukcją dla Debiana](https://docs.docker.com/engine/install/debian/). Po dodaniu oficjalnego repozytorium Dockera wykonaj poniższe polecenia. Na systemie z czystym SysV użyj skryptu startowego Dockera dostępnego w swojej dystrybucji.

```bash
apt-get update
apt-get install -y git util-linux docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
docker info
docker compose version
```

2. Pobierz gałąź main i zarejestruj usługę. Katalog docelowy jest argumentem instalatora. Pominięcie go instaluje usługę w bieżącym projekcie.

```bash
git clone --branch main https://github.com/Tomaciej73/roc_automatic.git
cd roc_automatic
./scripts/install.sh /opt/rocbot
cd /opt/rocbot
```

Instalator przygotowuje katalogi, tworzy brakujące ACC.ini i plik sekretów, sprawdza Compose, buduje obraz i rejestruje /etc/init.d/roc przez update-rc.d. Na Debianie z generatorem SysV dla systemd dodaje zależność od docker.service. Nie uruchamia kont przed konfiguracją. Katalog instalacji i skrypty powinny być zapisywalne tylko przez administratora. Przy instalacji do innego katalogu sekrety wprowadź w lokalizacji docelowej.

3. Skonfiguruj ACC.ini i sekrety. Pozostawienie wszystkich kont wyłączonych uruchomi usługę bez ruchu do gry. Po zapisaniu plików uruchom usługę.

```bash
/etc/init.d/roc start
/etc/init.d/roc status
/etc/init.d/roc logs
```

## ACC.ini i Docker Secrets

Zapisz ACC.ini w kodowaniu UTF-8. W nazwach kont i kluczach pliku z hasłami można używać polskich liter. Pliki z poprzedniej wersji nadal działają. Przy aktualizacji zachowaj aliasy, nazwy użytkowników, światy, miasta i klucze haseł. W jednej sekcji nie powtarzaj tego samego ustawienia po polsku i po angielsku.

Każda sekcja `[konto:alias]` definiuje jedno konto. Alias jest publiczną nazwą używaną w logach. Użyj stałej wartości bez spacji i bez danych osobowych. Faktyczny login może być adresem e-mail. Nie wpisuj hasła do INI. Przykład w [ACC.example.ini](ACC.example.ini) zawiera dwa konta i wszystkie główne przełączniki.

- Zastąp `UZUPEŁNIJ` w polach `użytkownik` i `świat`. Podaj dokładny identyfikator worldId znany z własnego autoryzowanego źródła. Host eu0 nie przesądza o wartości worldId. Niezgodność wstrzyma konto.
- Ustaw `klucz_hasła` na nazwę klucza w pliku JSON. Domyślny plik to `secrets/passwords.json`. Wprowadź wartości lokalnie w bezpiecznym edytorze. Poniższy przykład pokazuje schemat z pustymi wartościami, które aplikacja odrzuci.
- Ustaw `włączone = tak` dla wybranych kont. Zduplikowany login zostanie odrzucony. Sekcja globalna dostarcza ustawienia domyślne. W sekcji konta można je nadpisać.
- Wybierz jedno miasto dla danego loginu spośród `Stolica`, `Egipt`, `Arabia`, `Majowie`. Konto musi mieć do niego dostęp. Jedyny dopuszczalny dostawca to `eu_tylko_odczyt`.

```json
{
  "pierwsze": "",
  "drugie": ""
}
```

Compose udostępnia tylko do odczytu jeden sekret plikowy `passwords` w `/run/secrets/passwords`. Proces odczytuje klucze dla włączonych kont. W lokalnym Compose źródłowy plik na hoście wymaga ochrony. Instalator nadaje INI i sekretom uprawnienia 0640, właściciela root i grupę procesu. Jeśli edytor wymienił plik, przywróć grupę i prawa, a następnie użyj `restart`, żeby odświeżyć montowania. Nie umieszczaj haseł w .env, repozytorium, argumentach poleceń ani logach.

### Ustawienia konta

| Opcja | Działanie |
| --- | --- |
| `moduły` | Nazwy z tabeli powyżej rozdzielone przecinkami, w kolejności rozpatrywania. Usunięcie nazwy wyłącza moduł. Pusta wartość pozostawia samą synchronizację |
| `diagnostyka` | Domyślnie `nie`. Ustaw `tak` w `[ogólne]` lub w konkretnym koncie. Wartość lokalna ma pierwszeństwo niezależnie od wersji |
| `minimalny_odstęp` | Minimalna przerwa w sekundach między żądaniami konta, domyślnie 10 |
| `odstęp_synchronizacji` | Zwykły odstęp synchronizacji w sekundach, domyślnie 1800, minimum 60 |
| `limit_czasu`, `maksymalne_opóźnienie` | Limity HTTP i narastającego opóźnienia w sekundach. Domyślnie 30 i 21600. Retry-After może wydłużyć przerwę |
| `rezerwa_pracowników`, `limity_wydatków` | Minimalna rezerwa i obiekt JSON z maksymalnymi kwotami na cykl. Każdy brakujący klucz ma limit 0 |
| `priorytety_produkcji`, `priorytety_budowy`, `priorytety_badań`, `priorytety_szkolenia`, `priorytety_bitew` | Listy dopuszczonych celów od najważniejszego, rozdzielone przecinkami. Pusta lista nie wybierze żadnego celu |
| `odbieraj_nagrody`, `kody_bonusowe` | Przełącznik darmowych nagród i lista kodów oddzielonych przecinkami. Bez zgadywania |
| `zezwól_na_klejnoty`, `zezwól_na_zakupy` | Tylko `nie`. Ustawienie `tak` unieważnia konfigurację konta |
| `numer_wznowienia` | Początkowo 0. Po usunięciu przyczyny trwałej pauzy zwiększ wartość i zrestartuj usługę |

Wzór konfiguracji włącza tylko moduły `statystyki` i `optymalizacja miasta` na pierwszym koncie oraz `statystyki` na drugim. Oba konta pozostają wyłączone do czasu ich skonfigurowania.

## Usługa i harmonogram

```bash
/etc/init.d/roc start
/etc/init.d/roc stop
/etc/init.d/roc restart
/etc/init.d/roc status
/etc/init.d/roc logs
```

Domyślne polecenia mają angielskie nazwy. Komunikaty pozostają po polsku. Dla zgodności z wersją 0.1.0-pre.2 skrypt akceptuje też polskie aliasy.

Usługa pracuje w tle. Skrypt czeka na gotowość kontenera. Powtórzenie polecenia nie tworzy drugiej instancji. Polecenie `status` zwraca 0 dla sprawnego procesu, 1 podczas uruchamiania lub po nieudanej kontroli działania, 3 dla zatrzymania i 4 przy niemożności ustalenia stanu Dockera. Błędne polecenie zwraca 2, brak narzędzia 5, a brak konfiguracji 6. `logs` śledzi plik przez tail -F. Ctrl+C kończy wyłącznie podgląd.

Docker stosuje `unless-stopped`. Ręczne `/etc/init.d/roc stop` dodatkowo zapisuje znacznik .manual-stop, respektowany przy starcie systemu. Jawny start lub restart usuwa znacznik po poprawnym uruchomieniu. Do zarządzania usługą używaj powyższych poleceń. SIGTERM zatrzymuje przydzielanie pracy, daje zadaniom 8 sekund na domknięcie, anuluje pozostałe i zamyka klientów HTTP oraz bazę. Limit zatrzymania kontenera wynosi 35 sekund.

APScheduler odtwarza jeden termin dla każdego włączonego konta. Przeterminowane zadanie rusza przy starcie, przyszły termin pozostaje w mocy. Kolejna synchronizacja uwzględnia potwierdzone końce produkcji i zwalnianie pracowników, jeśli dostawca udostępni te dane. Przekroczenie czasu odczytu gry może skutkować jednym ponowieniem przez Tenacity. Błędy przejściowe opóźniają kolejne cykle. Hasło i sesja nie trafiają do bazy.

SQLite korzysta z WAL, transakcji i migracji user_version. Każde konto ma blokadę asyncio. Plik roc.lock chroni przed drugim demonem na tych samych danych. Przed każdą zmianą oczekującą na potwierdzenie silnik zapisuje jej identyfikator. Po niejednoznacznym wyniku uzgadnia stan z dostawcą i nie wysyła operacji ponownie. Po jednej zmianie czeka na świeży odczyt. Tę ścieżkę testuje MockGameProvider. Nie zmieniaj aliasu, loginu, miasta ani świata bez potrzeby, ponieważ tworzą tożsamość stanu.

## Pliki i logowanie

[.env](.env) zawiera wyłącznie ustawienia infrastruktury. Używaj prostych wpisów KEY=value, bez cudzysłowów, spacji, podstawień i komentarzy na końcu linii. Ścieżki względne są liczone od katalogu projektu. Dla wielu instalacji użyj odrębnych katalogów i nazw COMPOSE_PROJECT_NAME. Instalator rejestruje jedną usługę o nazwie roc.

| Ustawienia | Wartości domyślne |
| --- | --- |
| ROC_LOG_DIR, ROC_DATA_DIR | ./var/log, ./var/data |
| ROC_CONFIG, ROC_SECRETS | ./ACC.ini, ./secrets/passwords.json |
| ROC_UID, ROC_GID | 10001 i 10001. Zarezerwuj osobne identyfikatory |
| ROC_MOUNT | /srv/rocbot w kontenerze |
| ROC_TZ | Europe/Warsaw, nazwa IANA |
| ROC_LOG_BYTES, ROC_ARCHIVES, ROC_RETENTION_DAYS | 5242880 bajtów, 10 archiwów gzip, 30 dni |
| ROC_VERSION | Tag obrazu, początkowo 0.1.0-pre.2 |

Aby użyć /var/log/roc, ustaw `ROC_LOG_DIR=/var/log/roc` przed instalacją lub ponów instalator po zmianie. Wskaż dedykowane katalogi. Instalator zmienia ich właściciela i uprawnienia. Przed zmianą katalogu danych zatrzymaj usługę i przenieś całą dotychczasową zawartość.

Plik `roc.log` zawiera czas, poziom, alias, moduł, świat, operację, wynik i czas trwania mierzonej czynności. Strumienie stdout i stderr procesu są przechwytywane od inicjalizacji logowania, stdin nie jest odczytywany. Ustawienie `diagnostyka = tak` dodaje czasy HTTP, statusy, zweryfikowane typy wiadomości, planowanie i ślad stosu bez treści wyjątków, zmiennych lokalnych czy danych żądań. Logi pozostają na hoście po zatrzymaniu i wymianie kontenera. Rotacja jest wewnętrzna, bez potrzeby uruchamiania logrotate. Chronić należy również archiwa i bazę.

Poziomy dziennika to DIAGNOSTYKA, INFORMACJA, OSTRZEŻENIE, BŁĄD i BŁĄD KRYTYCZNY. Wpisy mają polskie etykiety. Techniczne identyfikatory gry, nazwy wyjątków, ścieżki i numery wierszy w śladach stosu zachowują oryginalne brzmienie. Zmieniając wersję, uwzględnij nowe etykiety we własnych filtrach logów. Same pliki archiwalne pozostają bez zmian.

Przykładowy komunikat po uruchomieniu bez aktywnych kont

```text
2026-01-01 12:00:00 [INFORMACJA] [-] [usługa] świat=- operacja=uruchomienie wynik=brak aktywnych kont
```

## Aktualizacja i kopia zapasowa

Przed aktualizacją wykonaj kopię. Poniższy przykład zakłada standardowe ścieżki, katalog instalacji /opt/rocbot i oddzielny katalog źródeł.

```bash
/etc/init.d/roc stop
umask 077
tar -C /opt/rocbot -czf "/root/roc-$(date +%F-%H%M%S).tar.gz" .env ACC.ini var/data var/log secrets
```

Kopia zawiera sekrety. Przechowuj ją zaszyfrowaną poza VPS. Dla własnych ścieżek uwzględnij także pliki zewnętrzne. Przy odtwarzaniu zatrzymaj usługę, odtwórz komplet plików z tej samej kopii i przywróć prawa właściciela. Nie łącz starego pliku WAL z nową bazą. Przy powrocie do starszego schematu użyj zgodnej wersji obrazu i kopii sprzed migracji.

W katalogu źródeł wykonaj poniższe polecenia. Instalator zachowuje istniejące docelowe .env, ACC.ini, sekrety i bazę. Przed budowaniem porównaj .env z nową wersją i ustaw docelowy ROC_VERSION zgodny z VERSION.

```bash
git fetch origin --prune
git switch main
git pull --ff-only
diff -u /opt/rocbot/.env .env
./scripts/install.sh /opt/rocbot
/etc/init.d/roc start
/etc/init.d/roc status
```

## Budowanie i weryfikacja lokalna

```bash
docker compose config -q
./scripts/prerelease.sh
```

Skrypt korzysta z VERSION lub argumentu w formacie `X.Y.Z-pre.N`. Weryfikuje składnię Bash, Compose, Ruff, formatowanie i Pytest w etapie verify, a potem buduje tymczasowy obraz i testuje go przez scripts/smoke.sh. Test używa osobnego projektu z wyłączonymi kontami. Sprawdza wszystkie polecenia init.d, ponowny start bez dublowania procesu, kontrolę działania, awarię przy niepoprawnym INI, automatyczny restart, wymianę kontenera, trwałość SQLite i ręczny stop. Po sukcesie nadaje lokalny tag. Za firmowym proxy można wskazać zaufany pakiet CA przez PIP_CA_FILE. BuildKit montuje go tylko na czas instalacji zależności.

Dla przyszłego wydania stabilnego użyj na przykład `./scripts/release.sh 0.1.0`. Przed nadaniem znacznika muszą przejść te same testy. Skrypty nie publikują obrazów ani nie zmieniają tagu uruchomionej usługi. Aby przełączyć obraz lokalnie, ustaw ROC_VERSION i użyj restart. Wersja widoczna przy starcie pochodzi z pliku VERSION wewnątrz obrazu. Tryb diagnostyczny jest od niej niezależny.

## Diagnostyka

| Objaw | Co sprawdzić |
| --- | --- |
| Usługa działa poprawnie, ale brak synchronizacji | Kontrola działania sprawdza blokadę procesu i aktualność pliku alive. Sprawdź `włączone`, `oczekujące_zadania`, `kolejna_synchronizacja` i `wstrzymano` w roc.log |
| Nieprawidłowa konfiguracja konta lub błędna konfiguracja | Sprawdź numer sekcji, nazwy pól, składnię i powtórzenia. Błąd struktury INI lub ustawień ogólnych zatrzymuje start. Błąd wartości jednego konta wyłącza tę sekcję |
| Sprawdzenie danych logowania i dostawcy | Sprawdź JSON, klucz konta i prawa pliku. Po poprawce uruchom usługę ponownie |
| Świat gry jest inny niż w konfiguracji lub utracono sesję | Sprawdź świat i inne sesje. Po usunięciu przyczyny zwiększ `numer_wznowienia` i uruchom usługę ponownie |
| Serwer zablokował dostęp, wymaga weryfikacji lub wystąpił błąd protokołu | Konto pozostaje wstrzymane również po restarcie. Wyjaśnij blokadę z dostawcą lub zweryfikuj kontrakt przed wznowieniem. RoCBot nie obchodzi CAPTCHA ani mechanizmów antybotowych |
| Odroczono ponowienie | Poczekaj na zapisany termin. Częste restarty nie przyspieszą pracy |
| Brak roc.log lub nie udało się uruchomić usługi | Sprawdź dostępność Dockera, wersję obrazu, ścieżki i prawa UID/GID do katalogów. Przy braku zapisu na hoście sam proces nie może utrwalić błędu w tym pliku |
| Funkcja nieobsługiwana | Sprawdź pole `powód` i tabelę funkcji. Moduły bez obsługi w grze możesz usunąć z listy `moduły` |
