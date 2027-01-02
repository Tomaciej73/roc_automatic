# RoCBot 0.16.3

Usługa dla Debiana prowadzi osobne sesje kont Rise of Cultures, synchronizuje stan przez HTTPX, planuje pracę w APScheduler i zapisuje wyniki w SQLite WAL. Działa bez przeglądarki, panelu WWW i konsoli interaktywnej.

**Domyślnie wszystkie konta są wyłączone.** Po włączeniu konto loguje się również w trybie obserwacji i symulacji. Może to zakończyć sesję telefonu. Używaj usługi wyłącznie w zakresie posiadanej zgody. Nie kopiuj tokenów z HAR.

W stolicy na kliencie 1.153.0 bot odczytuje stan miasta, rozpoznaje warianty farm z bieżącego katalogu i może wykonywać wybrane operacje po ich włączeniu. Na VPS zaobserwowano w 0.6.0 potwierdzenie uzupełnienia farmy i problem przy odbiorze oddziałów. Poprawki od 0.6.1 sprawdzono tylko lokalnie. Szczegóły zawierają [kontrakt EU](docs/contract.md), [opis protokołu gry](docs/protocol.md), [historia zmian](CHANGELOG.md) i [lista dalszych prac](.ai/todo.md).

### Powrót po utracie sesji

Gdy serwer odrzuci sesję (HTTP 401, 417 lub odmowa REQUEST_SESSION_EXPIRED), bot usuwa ją i wyświetla termin kolejnego logowania. Gra nie podaje, czy sesja wygasła, czy konto otwarto na innym urządzeniu. Domyślne `wznowienie_sesji_po = 1800` oznacza 30 minut. Ustawienie 0 pozostawia ręczne wznowienie. Jeśli konto ma w SQLite pauzę `session_taken` z wersji 0.5.0, dodatnia wartość wystarczy do jego przywrócenia przy starcie usługi. Termin jest liczony od utraty sesji. Jeśli już minął, konto może wystartować od razu.

Przy wyczerpaniu godzinowego limitu bot czeka na zwolnienie miejsca. Kolejne utraty sesji nie zwiększają licznika awarii. Nadal obowiązują blokady z powodu błędu uwierzytelnienia, dodatkowej weryfikacji lub nierozliczonego zapisu. Po zalogowaniu bot pobiera świeży stan i nie ponawia zleceń bez odpowiedzi. Zlecenie odrzucone razem z sesją nie zostało wykonane, więc może zostać zaplanowane od nowa. Po trzeciej takiej odmowie z rzędu bot odkłada je do zmiany stanu miasta.

### Odbiór wojska przerwany w 0.6.0

Jeżeli po `POST collect_units → 200` pojawił się `ProtocolError` z `collections.py:352`, pozostaw bazę i `numer_wznowienia` bez zmian. Przy aktualizacji zachowaj ten sam świat, miasto i login. Do sprawdzenia wyniku użyj `dostawca = eu_potwierdzone` i `tryb = symulacja`. Przy włączonym wykonaniu po uzgodnieniu mogą ruszyć inne operacje.

Wersja 0.6.1 wznawia sprawdzenie pojedynczego oczekującego odbioru z powodem `uncertain`. Przed nadpisaniem starego odczytu zapisuje dane z właściwych koszar. Jeśli zniknęły oczekiwane wpisy i zgadza się przyrost, bot rozlicza odbiór raz. Jeśli przyrost się nie zgadza albo brakuje pierwotnego stanu, bot nie dolicza jednostek i postępuje jak po utracie odpowiedzi (opis niżej).

Sprawdź `/etc/init.d/roc status`, pole `nierozliczone` i wpisy `collect_units` w JSONL. Zachowaj bazę. Do diagnozy wystarczą liczniki typów komunikatów, spodziewana liczba żołnierzy oraz liczebność przed i po. Nie przesyłaj danych logowania ani całej bazy.

## Co odświeża bot

Po każdym logowaniu bot pobiera stan konta, katalog budynków, a na obsługiwanej wersji klienta także liczbę miejsc handlowych. Dzieje się to również przy wyłączonych modułach. Nie trzeba ustawiać `moduły = ALL`. Ta opcja włącza zadania i w trybie wykonania może zezwolić na zmiany w grze.

Każdy cykl ponownie pobiera `startup`. Z odpowiedzi odczytuje m.in. aktualne salda, stan pracowników, przydziały, budynki, ich poziomy, dekoracje, kulturę, pojemność i wpisy kolejek, czasy produkcji, badania, zadania oraz incydenty. Katalog budynków obowiązuje w obrębie sesji. Po zmianie budynku stosowana jest definicja odpowiadająca jego aktualnej nazwie. Brak danych nie jest uzupełniany na potrzeby decyzji ze starej sesji. Przy włączonej diagnostyce log pokazuje m.in. zmianę liczby pracowników i liczbę budynków ze zmianą poziomu.

## Możliwości modułów

| Moduł w pliku konta | Dostawca EU | Dodatkowe reguły testowane lokalnie |
|---|---|---|
| Sesje i synchronizacja | Logowanie, wybór świata z odpowiedzi, wznowienie po utracie sesji, odczyt miasta, magazynu i wybranych DTO | Retry-After, utrata sieci, restart i separacja kont |
| statystyki | Salda, liczba budynków, wielkość kolejki i statystyki zweryfikowanych przyrostów za 1 h, 24 h i łącznie | Wyniki walk z potwierdzeń syntetycznych |
| pracownicy | Liczba wolnych i zajętych, przydziały i prognozy zwolnienia | Rezerwa i rozdzielenie dostępnych pracowników na oferty |
| zbieranie zasobów | Monety, żywność i towary ze wszystkich domów, farm i warsztatów z katalogu oraz opcjonalnie punkty badań ze Stonehenge | Weryfikacja odpowiedzi oraz rozliczenie po restarcie |
| produkcja | Farmy i warsztaty: start, uzupełnianie i wybór czasu. Poziom, czasy, koszt, plon i obsada z gry | Ranking według braków i wydajności na pracownika |
| incydenty | Sprawdzanie nowych, wysłanie ludzi i odbiór nagrody w stolicy | Obsada po rezerwie, bez klejnotów |
| budowa i ulepszenia | Rozpoczynanie i odbiór ulepszeń. Nowych budynków i ekspansji bot nie stawia | Sprawdzenie wymagań, rezerw i kolejności |
| badania | Wpłata punktów, odblokowanie badania i wpłaty we własny cud | Kolejka `punkty_badań`, priorytety i rezerwy |
| szkolenie wojska | Kolejki, obsada, liczebność i opcjonalny odbiór oddziałów. Opcjonalne szkolenie od zera i uzupełnianie wszystkich rodzajów wojsk | Jednostki, ceny i czasy z katalogu gry |
| bitwy | Regiony kampanii, dowódcy i wybrane terminy | Sprawdzanie prób, dowódcy i limitu strat dla czterech rodzajów walk |
| sojusz | Typ miasta i lista produkcji | Limity wkładu oraz wybór oferty |
| handel | Sprzedaż nadwyżek, zakup braków z rynku i odbiór zapłaty | Ceny i limity z katalogu, zapas na plany, cele i rezerwy |
| nagrody | Bonus dzienny i zadania dzienne. Zadania fabularne tylko do odczytu | Filtr darmowych propozycji i termin ważności |
| kody bonusowe | Brak zapisu EU | Lista użytkownika, historia, odrzucanie powtórzeń i kodów wygasłych |
| optymalizacja miasta | Lokalne wskazówki po polsku, jeśli są dostępne definicje | Ruch, obrót, zamiana, zasięg statyczny, progi premii i ochrona wybranych pól. Bez zmian w grze |

Reguły lokalne wymagają propozycji z danymi technicznymi. Symulacja na koncie nie tworzy brakujących ofert. Testowego dostawcy nie można wybrać w konfiguracji.

## Uruchamianie bezpośrednio przez Docker Compose

W istniejącym klonie z przygotowanymi katalogami `konta` i `secrets` ustaw `ROC_VERSION=latest` w lokalnym .env. Polecenia uruchom w katalogu projektu.

```bash
docker compose config -q
docker compose up -d
docker compose ps
docker compose logs --tail 100 roc
```

Ustawienie `pull_policy: build` kieruje Compose do lokalnego Dockerfile przy każdym `up`. Warstwy mogą pochodzić z pamięci podręcznej. Nazwa `rocbot:${ROC_VERSION}` to lokalny tag. Budowanie może wymagać pobrania obrazu bazowego Pythona i zależności. Samo `docker compose build` buduje obraz bez uruchamiania usługi.

### Nowa wersja gry

Przy logowaniu bot porównuje wersję gry z tą, na której go sprawdzono. Gdy jest inna, pobiera dwa publiczne pliki klienta (około 150 MB, tylko do pamięci), odtwarza z nich format wiadomości i porównuje te, których używa. Adresy plików podaje strona gry. Na czas sprawdzania potrzeba około 400 MB wolnej pamięci.

| Wynik | Działanie |
|---|---|
| Bez istotnych zmian | Praca trwa, w logu jest „Nowa wersja gry …, zgodna” |
| Zmieniony format | Zlecenia wstrzymane, miasto nadal czytane, w logu lista zmian |
| Nie udało się sprawdzić | Zlecenia wstrzymane, ponowna próba najwcześniej po godzinie |

Wynik jest zapisany w `client-check.json` w katalogu danych i wspólny dla wszystkich kont. Porównanie dotyczy formatu. Zmiany zasad gry przy tym samym formacie nie wykryje, wtedy chronią potwierdzenia zleceń i limit odmów. `numer_wznowienia` nie jest potrzebny.

### Aktualizacja w istniejącym klonie z init.d

Zachowaj kopię prywatnych plików i danych według instrukcji poniżej. Przed pierwszym uruchomieniem nowej wersji sprawdź `tryb` w plikach kont. Dawne `moduły = ALL` jest teraz prawidłowe i może uruchomić wcześniej pomijane konto.

Wersja 0.7.0 sama rozliczy zapisy, które od dawna czekają na potwierdzenie. Konto zatrzymane jeszcze przez starszą wersję najpierw trzeba wznowić, zwiększając raz `numer_wznowienia`. Dotyczy to powodów z HTTP 202, 401, 408 lub 417, „serwer odmówił odczytu” oraz „nie można przypisać wyniku do operacji”. Wyjątkiem jest pojedynczy odbiór wojska, który bot wznawia sam.

```bash
cd /opt/roc_automatic
git pull --ff-only
/etc/init.d/roc restart
/etc/init.d/roc status
docker compose logs --no-log-prefix --tail 100 -f roc
```

W instalacji wskazującej ten klon skrypt w /etc/init.d korzysta z aktualnego scripts/roc. Przy `ROC_VERSION=latest` aktualizacja nie wymaga zmian w .env, a numer wydania jest w komentarzu w .env.example i w logu startu. Gdy .env podaje numer inny niż VERSION, polecenia start i restart wyświetlają ostrzeżenie i stosują wersję projektu dla tego wywołania. Ręczne polecenia Compose nadal korzystają z lokalnego .env. Gdy brakuje obrazu albo powstał z innego kodu niż obecny, init.d buduje go od nowa. Budowa przerywa się, jeśli numer w `ROC_VERSION` nie zgadza się z plikiem VERSION. Każda budowa `latest` zostawia poprzedni obraz bez nazwy. Usuwa je `docker image prune`.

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

1. Skopiuj `konta/przyklad.example.ini` jako `konta/tomek.ini`. Nazwa pliku jest nazwą konta, także w logach. Zmień `użytkownik` i `świat` na wartości konta. Świat to identyfikator worldId. Host jest odczytywany z odpowiedzi. Niezgodność zatrzyma konto.
2. Hasło wpisz w `secrets/tomek.json`: `{"hasło": "HASŁO"}`. Kolejne konto to następna para plików, np. `konta/natalia.ini` i `secrets/natalia.json`. Puste hasła są odrzucane. Compose montuje oba katalogi tylko do odczytu. `/etc/init.d/roc start` i `restart` uruchomione jako administrator same nadają plikom grupę usługi i odbierają dostęp innym.
3. Zacznij od `tryb = obserwacja` i `włączone = tak` w pliku konta. Po sprawdzeniu świata, wersji i logów możesz przejść do symulacji. Każde konto musi mieć odrębny login i nazwę bez danych prywatnych.

```bash
/etc/init.d/roc start
/etc/init.d/roc status
/etc/init.d/roc logs
/etc/init.d/roc restart
/etc/init.d/roc stop
```

Polecenie logs śledzi plik. Ctrl+C kończy podgląd. Status pokazuje stan kontenera, aliasy, stan kont, przyczynę przerwy, ostatnią synchronizację, następny termin i liczbę nierozliczonych operacji. Kod 0 dotyczy zdrowia procesu, nawet gdy część kont jest wstrzymana. Kod 1 oznacza inicjalizację lub awarię, 3 zatrzymanie, 4 niedostępny Docker. Kod 6 podczas startu oznacza problem z konfiguracją. Jeżeli wszystkie konta odpadną przez błędy konfiguracji, uruchomiony bezpośrednio proces przestaje potwierdzać gotowość.

Docker stosuje unless-stopped. Ręczne stop tworzy .manual-stop, uwzględniane podczas rozruchu. Jawny start lub restart usuwa znacznik po udanym uruchomieniu. SIGTERM zamyka harmonogram i klientów HTTP. Po starcie odtwarzane są terminy oraz pauzy, bez zapisywania haseł i sesji w bazie.

## Pliki kont

```text
konta/tomek.ini        ustawienia konta tomek
konta/natalia.ini      ustawienia konta natalia
secrets/tomek.json     {"hasło": "HASŁO"}
secrets/natalia.json   {"hasło": "HASŁO"}
```

[Pełny przykład](konta/przyklad.example.ini) używa UTF-8. Każdy plik ma jedną sekcję `[konto]` ze wszystkimi ustawieniami, więc konta w różnych erach nie wpływają na siebie. Pliki kont i haseł pozostają poza Git. Błąd w jednym pliku wyłącza tylko to konto, a log podaje plik i wiersz. Konto wyłącza `włączone = nie`.

### Przejście z ACC.ini

Starszy układ działa, dopóki `.env` wskazuje pliki. Aby go rozdzielić, w katalogu projektu wykonaj poniższe polecenia dla konta z sekcji `[konto:tomek]`. Skopiowany plik może zachować sekcje `[ogólne]` i `[konto:tomek]`, a plik hasła wpis `{"tomek": "HASŁO"}`. Gdy ACC.ini ma kilka kont, w każdej kopii zostaw tylko jedno.

```bash
cp ACC.ini konta/tomek.ini
cp secrets/passwords.json secrets/tomek.json
sed -i -e 's|^ROC_CONFIG=.*|ROC_CONFIG=./konta|' -e 's|^ROC_SECRETS=.*|ROC_SECRETS=./secrets|' .env
/etc/init.d/roc restart
```

Historia konta zostaje, bo bot rozpoznaje je po loginie, świecie i mieście.

Wybierz przełączniki `moduł_… = TAK` lub `NIE` w pliku konta. Bez listy `moduły` bot bierze włączone przełączniki w kolejności z pliku. Starszy format obsługuje nazwy oddzielone przecinkami, `moduły = ALL` i `moduły = wszystkie`. Przełączniki mogą nadpisać taką listę. Pusta lista bez włączonych przełączników oznacza samą synchronizację. Gdy nie ma listy ani przełączników, domyślnie działają statystyki. Skróty `walki`, `bonusy`, `incydenty` i `zakupy` odpowiadają modułom bitew, kodów, incydentów i ustawieniu zgody na symulację zakupów.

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

### Praca bez ręcznych wyborów

Z `priorytety_produkcji = AUTO` i `limity_wydatków = AUTO` bot sam układa kolejność. Najpierw uzupełnia wojsko, potem rozpoczyna ulepszenia, a reszta ludzi produkuje żywność i towary. Gdy na wojsko lub ulepszenie brakuje ludzi, kilka najwcześniej kończących się kolejek nie jest uzupełnianych, aż zwolni się dość osób. Wybiera towar, którego najbardziej brakuje na wojsko, ulepszenia i badania według kosztów z katalogu, i kolejkę, która wystarczy do następnego odczytu. Gdy nie ma nic do zrobienia, kolejny odczyt następuje po losowej przerwie 5–10 minut. Gdy surowców brakuje, drogie zlecenia czekają, a darmowe farmy pracują dalej. Bitew bot nie prowadzi.

Braki liczy w kolejności: wojsko, dostępne badania i ulepszenia, potem kolejne trzy kroki badań z ulepszeniami, które odblokują. Gdy warsztat z potrzebnym towarem stoi bez ludzi, bot nie uzupełnia mniej pilnych kolejek, aż zwolni się obsada. Towar, którego jest dość, ustępuje żywności. Kolejki nie uzupełnia też wtedy, gdy ten sam budynek ma bardziej opłacalny czas albo inny budynek da z tej samej obsady więcej tego samego towaru. Liczy się plon na godzinę i osobę z premią kultury. Trwające zlecenia kończą się normalnie, a `czasy_produkcji` nadal mają pierwszeństwo. Wpis `Najbliższe braki` w logu podaje towar, brakującą ilość i cel. Dopisek „miasto tego nie produkuje” oznacza, że żaden obecny budynek go nie wytwarza. Trzeba go zdobyć inaczej.

Przy pustej liście czasów bot porównuje plon na godzinę i pracownika, uwzględniając premię kultury, wagi i zapasy. Na farmie wiejskiej poziomu 6 katalog zawierał 200, 810 i 3200 żywności za 2, 10 i 60 minut. Przy premii 50% daje to około 300, 1215 i 4800. W tym przykładzie w trybie automatycznym wygrywają 2 minuty. Wpis `czasy_produkcji = 10, 2, 60, 120` preferuje 10 minut. Inne czasy pomija.

Na pustej farmie bot sprawdza aktualny poziom, odblokowane miejsca, wariant bez kosztu, przydział pracowników i rezerwy. Po każdym zleceniu ponownie pobiera stan. Czynna kolejka wymaga tej samej receptury, zgodnego czasu i tej samej obsady. Przy braku katalogu pozostają wcześniejsze warianty potwierdzone w HAR. Start bez katalogu jest możliwy tylko dla znanej farmy domowej z aktywnym wzorcem tego samego typu i poziomu. Konflikt definicji blokuje zlecenie. W DEBUG sprawdź `farm_variants`, `queue`, `barracks` i `roster`.

`plony_farmy_wiejskiej = {"6":{"2":300,"10":1215,"60":4800}}` podaje plon dla poziomu i czasu. To opcjonalne, ręczne porównanie w DEBUG. Nie wpływa na kolejność rzeczywistych zleceń. Dostępność receptury na serwerze wymaga osobnego potwierdzenia. Faktycznie zebrane ilości wynikają z potwierdzonych zmian salda.

### Handel

Cena zależy od ery towaru i pochodzi z katalogu gry, np. 10 żetonów za sztukę w epoce brązu, 15 w minojskiej i 20 w greckiej. Z katalogu są też największa oferta i pojemność portfela żetonów. Technologie mogą je podnieść.

- **Sprzedaż.** Bot liczy, ile towaru potrzeba na wojsko, ulepszenia i cztery kroki badań. Zachowuje tę ilość albo `cele_zapasów`, jeśli są większe, oraz `rezerwy_zasobów`. Wystawia najcenniejszą nadwyżkę, gdy sięga co najmniej jednej czwartej największej oferty i zapłata zmieści się w portfelu.
- **Zakup.** Bot kupuje brakujący towar, którego miasto nie wytwarza. Gra pozwala przyjąć tylko całą ofertę, więc wybiera wielkością najbliższą brakowi, najlepiej pokrywającą go w całości. `rezerwy_zasobów` z kluczem `trade_tokens` chronią żetony.
- **Czas.** Transakcja zajmuje handlarza. Po zakupie i po odbiorze zapłaty odpoczywa on godzinę, a po sprzedaży razem z miejscem handlowym.

Towary innych kultur, np. `deben`, `ankh` i `papyrus_scroll`, nie mają ceny w katalogu i nie ma ich na rynku. `limity_handlu = AUTO` zostawia tempo handlarzom, np. `{"create":4,"accept":2}` ustala limit na dobę. Pole `kursy_handlu` nie jest już używane.

### Szkolenie i odbiory

Poniższy przykład pozwala sprawdzić w **symulacji** koszt szkolenia, wolnych pracowników i planowane ilości. Zmień istniejące pola w sekcji konta. `AUTO` bierze koszt z katalogu gry i chroni `rezerwy_zasobów`. Stały limit dotyczy pojedynczej operacji, nie doby. Wartości z przykładu umożliwią wydatki po przejściu na wykonanie.

```ini
dostawca = eu_potwierdzone
tryb = symulacja
moduł_szkolenie_wojska = TAK
priorytety_szkolenia = AUTO
start_pustych_koszar = TAK
limity_wydatków = AUTO
moduł_zbieranie_zasobów = TAK
odbieraj_cud_świata = TAK
```

Szkolenie wymaga pustej kolejki, wolnej załogi ponad `rezerwa_pracowników` i ceny z katalogu. Niepełne oddziały są uzupełniane, a koszt jest proporcjonalny do brakujących jednostek. Brak danych o oddziałach lub kosztach blokuje start. Sprawdź najpierw liczby i cenę z grą, ponieważ ceny w zapisanym wyciągu z katalogu były ukryte. Nowe zezwolenia domyślnie mają wartość NIE.

Termin nagrody dziennej wynika z godziny resetu podanej przez grę. W nagraniach to 12:00 UTC, czyli 13:00 w Polsce zimą. Moduł nagród uwzględnia go przy planowaniu odczytu. Z `odbieraj_bonus_dzienny = TAK` bot odbiera darmowy bonus w trybie wykonania, najwyżej raz na dobę. Nagroda nie trafia do statystyk, bo jej skład codziennie się zmienia.

### Pozostałe odbiory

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

Odbiór nie wymaga priorytetów nowych zleceń, limitu zakupów ani zgody na klejnoty. Każdy odbiór ma osobne zezwolenie i wymaga odpowiedniego modułu. Dodatkowo rozpoznawane są odebranie brakującego łucznika oraz ukończenie ulepszenia farmy wiejskiej z poziomu 6 na 7.

Automatyczne kupowanie, wystawianie ofert, anulowanie, rozpoczynanie budowy, rozwiązywanie incydentów oraz prowadzenie bitwy pozostają wyłączone. Szczegóły nagrań opisuje [kontrakt EU](docs/contract.md).

Samą konfigurację i obecność wpisu hasła można sprawdzić bez logowania do gry i bez otwierania SQLite. Walidator zwraca kod 6 przy błędzie dowolnego konta.

```bash
docker compose build roc
docker compose run --rm --no-deps --pull never -T roc python -m rocbot.check_config
```

| Ustawienia | Znaczenie |
|---|---|
| dostawca, tryb | eu_tylko_odczyt obsługuje odczyt. eu_potwierdzone wymaga stolicy i wersji 1.153.0. Obserwacja raportuje, symulacja sprawdza propozycje bez zapisu zamiaru, wykonanie zezwala wyłącznie na obsługiwane zmiany. Wymaga eu_potwierdzone |
| diagnostyka | tak włącza DEBUG dla danego konta. Wielkość liter nie ma znaczenia. Ustawienie konta ma pierwszeństwo przed ogólnym |
| minimalny_odstęp, odstęp_synchronizacji, limit_czasu, maksymalne_opóźnienie | W sekundach. Odpowiednio 10, 1800, 30 i 21600. Zdarzenie lub potrzeba potwierdzenia może przyspieszyć odczyt. Retry-After może wydłużyć przerwę |
| limit_logowań, wznowienie_sesji_po | Domyślnie 3 logowania na godzinę. Po utracie lub konflikcie sesji domyślnie 1800 sekund przerwy. Wartość 0 wstrzymuje konto. Ponowne logowanie może wylogować telefon |
| numer_wznowienia | Po usunięciu przyczyny trwałej pauzy zwiększ liczbę i zrestartuj usługę. Nie usuwa nierozliczonych operacji |
| odstęp_odbioru_monet | Domyślnie 7200 sekund od czasu naliczania. Jest to ustawienie użytkownika, bez informacji o minimalnym progu serwera |
| rezerwa_pracowników, pracownicy_budowy, pracownicy_wojska | Liczby chronione przed przydziałem innym zadaniom. Uzupełnienie czynnej farmy nie zajmuje nowych pracowników |
| rezerwy_zasobów, cele_zapasów, limity_wydatków | Obiekty JSON z ilościami według identyfikatorów zasobów. Limit wydatków AUTO korzysta z cen katalogu, a pusty obiekt blokuje wydatki. Planowanie uwzględnia koszt wybranego badania i budowy, jeśli dostawca go przekazał |
| priorytety_produkcji, priorytety_budowy, priorytety_badań, priorytety_szkolenia, priorytety_bitew | Listy dozwolonych celów. Pusta lista wyłącza wybór. W produkcji kolejność rozstrzyga remis, a wagi nie narzucają procentowego podziału czasu |
| limity_strat | Osobne klucze pve, encounters, treasure, event. Brak klucza wyłącza tryb |
| limity_handlu | Liczba transakcji na dobę: `create` to sprzedaż, `accept` to zakup. `AUTO` znosi limit dobowy |
| limity_sojuszu | Maksymalne kwoty wkładu na propozycję |
| przerwa_między_odczytami | Dwie liczby sekund, domyślnie 300, 600. Po wysłanym zleceniu bot czyta miasto od razu, żeby je potwierdzić |
| punkty_badań | Kolejka celów, np. `badania, cud świata`. Punkty dostaje pierwszy cel, który ich potrzebuje. Gdy pierwszy jest cud, a brakuje punktów na całą skrzynię, bot na nie czeka. Można podać nazwę `Technology_…` lub `Wonder_…`. Wymaga modułu badań. `rezerwy_zasobów` z `research_points` zostawia zapas |
| prowadź_badania, rozwiązuj_incydenty | Domyślnie NIE. Badania wydają punkty badań i surowce, incydenty zajmują ludzi na czas z katalogu |
| praca_warsztatów, rozpoczynaj_ulepszenia, odbieraj_zadania | Domyślnie NIE. Warsztaty i ulepszenia wydają zasoby według cen z katalogu, w granicach `limity_wydatków` i `rezerwy_zasobów` |
| odbieraj_bonus_dzienny | Domyślnie NIE. Darmowy bonus dzienny, bez płatnych kroków |
| odbieraj_nagrody, kody_bonusowe | Przełącznik oraz lista własnych kodów. Brak automatycznego wyszukiwania |
| zarezerwowane_pola | Lista współrzędnych zajętych na potrzeby rozbudowy |
| zezwól_na_klejnoty, zezwól_na_zakupy | Tylko przy symulacji można dopuścić analizę płatnej propozycji. Brak obsługi płatnych operacji EU |

Przed wysłaniem zmiany baza zapisuje zamiar. Wstępny dowód z odpowiedzi zostaje w SQLite do ponownego odczytu. Po potwierdzeniu można od razu wybrać następną akcję. Nie kasuj bazy w celu ponowienia. Zmiana nagłówka sekcji zachowuje wszystkie oczekujące operacje.

Jeśli odpowiedź nie dotrze albo nie pasuje do zlecenia, bot zachowuje zamiar i przez co najmniej 5 minut tylko odczytuje stan. Potem rozlicza zlecenie według stanu miasta i wraca do pracy. W logu pojawia się jeden z wyników:

- `odrzucono`: serwer nie wykonał zlecenia. Bot nie wyśle go drugi raz, dopóki stan miasta się nie zmieni, na przykład po ukończeniu kolejnej produkcji albo ręcznym odbiorze w grze.
- `wynik nieznany`: stan miasta już się zmienił, ale zysku nie da się potwierdzić, więc nie trafia do statystyk.

Jeśli zabrakło samego połączenia, żądanie nie wyszło. Takie zlecenie bot planuje od nowa po kolejnym odczycie. Gdy odpowiedź pokazuje wydatek większy niż koszt zlecenia, konto zatrzymuje się do ręcznego wznowienia.

## Środowisko, diagnostyka i aktualizacja

Plik .env jest lokalny i ignorowany przez Git. [Wzór](.env.example) zawiera wszystkie wymagane klucze Compose. Używaj wpisów KEY=value bez spacji, cudzysłowów, podstawiania i komentarzy na końcu. Nie wpisuj haseł. Ścieżki względne liczone są od katalogu projektu.

| Zmienne | Zastosowanie |
|---|---|
| COMPOSE_PROJECT_NAME, ROC_VERSION | Nazwa instalacji i lokalny tag obrazu. `latest` nie wymaga zmian po aktualizacji. Można też podać numer zgodny z VERSION |
| ROC_LOG_DIR, ROC_DATA_DIR | Katalogi na hoście. Domyślnie ./var/log i ./var/data. Przed zmianą katalogu danych zatrzymaj usługę i przenieś kompletną bazę |
| ROC_CONFIG, ROC_SECRETS | Katalog kont i katalog haseł. Domyślnie ./konta i ./secrets. Starszy układ z plikami ./ACC.ini i ./secrets/passwords.json nadal działa |
| ROC_UID, ROC_GID, ROC_MOUNT | Dedykowane identyfikatory procesu i punkt montowania w kontenerze |
| ROC_TZ, ROC_CONSOLE | Strefa IANA i format Docker Logs. Dostępne wartości to 1, color, debug, plain, json, 0 |
| ROC_LOG_BYTES, ROC_ARCHIVES, ROC_RETENTION_DAYS | Rotacja, liczba archiwów gzip i retencja w dniach |

### Jak bot rozpoznaje konto po aktualizacji lub przenosinach

Od wersji 0.3.1 bot szuka profilu po skrócie loginu (`użytkownik` bez rozróżniania wielkości liter), świecie i mieście. Przy pierwszym starcie automatycznie aktualizuje bazę. W diagnostyce wpis `[Baza] Odnaleziono zapisany profil` potwierdza dopasowanie. Jeśli spodziewasz się historii, a widzisz `Utworzono nowy profil w bazie`, sprawdź ścieżkę ROC_DATA_DIR i ustawienia profilu.

| Zmiana | Skutek |
|---|---|
| Inna nazwa pliku konta, np. `tomek.ini` na `tomasz.ini` | Historia, terminy, limity, pauzy i nierozliczone operacje zostają przy koncie |
| Zmiana hasła | Historia zostaje. Plik z hasłem musi mieć nazwę konta. Bez prawidłowej wartości konto czeka na poprawę konfiguracji |
| Inny login, świat lub miasto | Osobny profil. Poprzedni pozostaje w bazie |
| Nowy VPS | Zatrzymaj poprzednią usługę i przenieś cały katalog ROC_DATA_DIR wraz z plikami SQLite, własny .env oraz katalogi `konta` i `secrets`. Sam klon Git nie zawiera historii. Sprawdź prawa dostępu do plików i uruchom tylko jedną instancję |

Gdy starsza wersja zapisała kilka historii dla tego samego profilu, bot wstrzymuje to konto przed logowaniem. Status i logi zgłoszą konflikt. Zachowaj kopie wszystkich historii do sprawdzenia nierozliczonych operacji. Pole `numer_wznowienia` nie rozstrzyga konfliktu.

### Które konto jest widoczne w logach

Nazwa w logach to nazwa pliku konta, np. `konta/tomek.ini`. Starsze pliki z polami `alias_logów` i `klucz_hasła` nadal działają, ale nie są już potrzebne.

W pliku konta pozostaw `świat = 2`. W konsoli i statusie zobaczysz `tomek@EU2`. Plik JSONL zachowuje oddzielne pola `account` i `world` oraz pełny czas z datą. Pole `message` zawiera krótki komunikat, a `details` zawiera wartości do filtrowania.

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
- `ROC_CONSOLE=debug` ukrywa INFO w kolorowym widoku Dockera. Włącz też `diagnostyka = tak` w pliku konta. Błędy i ostrzeżenia pozostają widoczne. Oba pliki zachowują INFO.
- `ROC_CONSOLE=plain` jest przydatne, gdy podgląd pokazuje kody ANSI jako tekst. `ROC_CONSOLE=json` zapisuje do strumieni kontenera po jednym obiekcie JSON w wierszu. `0` wyłącza kopię w konsoli.
- `var/log/roc.jsonl` zawiera zdarzenia procesu z czasem i strefą, poziomem, kanałem technical lub business, kontem, światem, modułem, operacją, wynikiem i szczegółami. Wartości liczbowe, logiczne i null zachowują swoje typy. Oba pliki mają osobną rotację i retencję. Uwzględnij miejsce na dwa zestawy archiwów.
- DEBUG pokazuje m.in. metodę i status HTTP, czasy, wersję klienta, serwer, wielkość odpowiedzi startowej, liczebność typów protobuf, wykryte grupy pracowników oraz kolejki farm. Numer farmy pochodzi z kolejności położenia w mieście. Czasy w `details.durations` są w sekundach, a `details.end` to czas uniksowy. Nazwa operacji `roster` oznacza analizę pracowników. Przy braku danych pole `details.reason` wskazuje przyczynę.

Po zmianie .env lub pliku konta odtwórz kontener. Polecenia z jq są opcjonalne i dotyczą domyślnej ścieżki logów.

```bash
docker compose up -d --force-recreate
docker compose logs --no-log-prefix -f --tail 100 roc
tail -n 100 var/log/roc.jsonl
tail -n 500 var/log/roc.jsonl | jq -c 'select(.level=="DEBUG" and .account=="tomek")'
tail -n 500 var/log/roc.jsonl | jq 'select(.operation=="roster" or .operation=="queue")'
```

Domyślny plik tekstowy to `var/log/roc.log`. Poziomy to DIAGNOSTYKA, INFORMACJA, OSTRZEŻENIE, BŁĄD i BŁĄD KRYTYCZNY. Logi obejmują alias, świat, czynność, wynik, czasy, powody pominięcia i dane dotyczące danej operacji. Debugowanie nie wypisuje treści HTTP, haseł, cookies ani kodów bonusowych. Przed udostępnieniem sprawdź aliasy, identyfikatory i stan konta w logach. Surowy HAR, baza i kopie zapasowe mogą zawierać dane prywatne.

Przed aktualizacją wykonaj chronioną kopię .env, katalogów `konta` i `secrets` oraz całego ROC_DATA_DIR. Na czas kopiowania plików bazy zatrzymaj usługę. Jeśli aktualizujesz starszy klon, zabezpiecz .env przed zmianą rewizji, ponieważ poprzednio był śledzony. Porównaj plik z .env.example, dodaj brakujące ustawienia i ustaw `ROC_VERSION=latest`. Migracje SQLite są automatyczne. Przy powrocie do starego wydania przywróć bazę z kopii.

### Jak przygotować wyciąg z katalogu gry

Po pełnym logowaniu z `diagnostyka = TAK` następujące polecenie odczytuje z bieżącego roc.jsonl ostatni wyciąg ze statycznych definicji. Nie łączy się z grą. Przy wielu kontach wybiera ostatni wpis niezależnie od profilu.

```bash
docker compose exec -T roc python -m rocbot.catalog > katalog.json
```

Sprawdź wynik przed udostępnieniem. Wyciąg zawiera wybrane nazwy typów, pola liczbowe i strukturę definicji farm, koszar oraz incydentu ze skrzynią. Numery pól objaśnia [kontrakt](docs/contract.md). Służy do weryfikacji kosztów i czasów. Pełny katalog może być niedostępny, jeśli serwer zwróci tylko odniesienie do wersji danych. Wtedy program zgłosi brak wyciągu.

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

Raport jest lokalny. Liczby zgodnych żądań opisują porównanie pól z nagraniem. Budynki, pracownicy i kolejki pochodzą z ostatniego odczytu miasta. Wynik nie poświadcza działania klienta na serwerze.

Pełną treść nagrania z nazwami pól pokazuje dekoder. Tokeny, nicki i nazwy sojuszy są w nim ukryte.

```bash
PYTHONPATH=src python -m rocbot.protocol.har /ścieżka/do/nagrania.har
PYTHONPATH=src python -m rocbot.protocol.har /ścieżka/do/nagrania.har --wpis 39
```

[Opis protokołu](docs/protocol.md) zawiera instrukcję nagrywania HAR, listę 263 operacji gry, znaczenie odmów i sposób odtworzenia schematu po aktualizacji gry. Dalsze kroki opisuje [procedura po zmianie klienta](.ai/workflow.md#procedura-po-zmianie-klienta).
