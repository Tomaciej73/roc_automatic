# RoCBot 0.2.0

Usługa dla Debiana prowadzi osobne sesje kont Rise of Cultures, synchronizuje stan przez HTTPX, planuje pracę w APScheduler i zapisuje wyniki w SQLite WAL. Działa bez przeglądarki, panelu WWW i konsoli interaktywnej.

**Domyślnie wszystkie konta są wyłączone.** Po włączeniu konto loguje się również w trybie obserwacji i symulacji. Może to zakończyć sesję telefonu. Używaj usługi wyłącznie w zakresie posiadanej zgody. Nie kopiuj tokenów z HAR.

Dostawca EU obsługuje odczyt. Wersja klienta 1.153.0 ma dodatkowy adapter do wybranych odbiorów i uzupełniania czynnych kolejek farm w stolicy. Zakres sprawdzono na lokalnym HAR i przez HTTPX MockTransport. Nie przeprowadzono testów na żywym koncie ani ciągłego testu pracy na VPS. Zobacz [kontrakt z mapą pól i brakującymi danymi](docs/contract.md), [historię zmian](CHANGELOG.md) oraz [listę dalszych prac](.ai/todo.md).

## Możliwości modułów

| Moduł w ACC.ini | Dostawca EU | Dodatkowe reguły testowane lokalnie |
|---|---|---|
| Sesje i synchronizacja | Logowanie, wybór świata z odpowiedzi, wznowienie po 401, pauza po konflikcie, odczyt miasta, magazynu i wybranych DTO | Retry-After, utrata sieci, restart i separacja kont |
| statystyki | Salda, liczba budynków, wielkość kolejki i statystyki zweryfikowanych przyrostów za 1 h, 24 h i łącznie | Wyniki walk z potwierdzeń syntetycznych |
| pracownicy | Liczba wolnych i zajętych, przydziały i prognozy zwolnienia | Rezerwa i rozdzielenie dostępnych pracowników na oferty |
| zbieranie zasobów | Wybrane domy, farmy i iron_pendant, bez ratusza i specjalnych produkcji | Weryfikacja odpowiedzi oraz rozliczenie po restarcie |
| produkcja | Uzupełnienie trzeciego miejsca dwóch receptur pracujących farm z tymi samymi pracownikami | Ranking według wag, kosztów, zapasów, premii i wydajności, jeśli oferta podaje uzysk |
| budowa i ulepszenia | Odczyt budynków i ekspansji | Sprawdzenie miejsca, wymagań, rezerw i kolejności |
| badania | Kody stanów i wkłady | Wybór propozycji i rezerwy |
| szkolenie wojska | Typy oddziałów i pole liczbowe DTO | Limity i uzupełnianie według stanu i szkolenia |
| bitwy | Regiony kampanii, dowódcy i wybrane terminy | Sprawdzanie prób, dowódcy i limitu strat dla czterech rodzajów walk |
| sojusz | Typ miasta i lista produkcji | Limity wkładu oraz wybór oferty |
| handel | Odczyt liczby miejsc handlowych | Wycena nadwyżek i deficytów, limity ofert |
| nagrody | Stan zadań i codziennego bonusu | Filtr darmowych propozycji i termin ważności |
| kody bonusowe | Brak zapisu EU | Lista użytkownika, historia, odrzucanie powtórzeń i kodów wygasłych |
| optymalizacja miasta | Lokalne wskazówki po polsku, jeśli są dostępne definicje | Ruch, obrót, zamiana, zasięg statyczny, progi premii i ochrona wybranych pól. Bez zmian w grze |

Reguły lokalne wymagają propozycji z danymi technicznymi. Symulacja na koncie nie tworzy brakujących ofert. Testowego dostawcy nie można wybrać w konfiguracji.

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

Polecenie logs śledzi plik. Ctrl+C kończy podgląd. Status pokazuje stan kontenera, aliasy, stan kont, przyczynę przerwy, ostatnią synchronizację, następny termin i liczbę nierozliczonych operacji. Kod 0 dotyczy zdrowia procesu, nawet gdy część kont jest wstrzymana. Kod 1 oznacza inicjalizację lub awarię, 3 zatrzymanie, 4 niedostępny Docker.

Docker stosuje unless-stopped. Ręczne stop tworzy .manual-stop, uwzględniane podczas rozruchu. Jawny start lub restart usuwa znacznik po udanym uruchomieniu. SIGTERM zamyka harmonogram i klientów HTTP. Po starcie odtwarzane są terminy oraz pauzy, bez zapisywania haseł i sesji w bazie.

## ACC.ini

[Pełny przykład](ACC.example.ini) używa UTF-8. Sekcja ogólna ustawia domyślne czasy i diagnostykę. Ustawienia konta mają pierwszeństwo. Nazwy modułów rozdzielaj przecinkami, w kolejności rozpatrywania. Usunięcie nazwy wyłącza moduł. Pusta lista oznacza samą synchronizację.

Poniższy fragment w sekcji konta pozwala sprawdzić propozycje EU bez wysyłania zmian.

```ini
dostawca = eu_potwierdzone
miasto = Stolica
tryb = symulacja
moduły = statystyki, pracownicy, zbieranie zasobów, produkcja
priorytety_produkcji = food
wagi_produkcji = {"food":50,"coins":40,"goods":10}
```

| Ustawienia | Znaczenie |
|---|---|
| dostawca, tryb | eu_tylko_odczyt obsługuje odczyt. eu_potwierdzone wymaga stolicy i wersji 1.153.0. Obserwacja raportuje, symulacja sprawdza propozycje bez zapisu zamiaru, wykonanie zezwala wyłącznie na obsługiwane zmiany. Wymaga eu_potwierdzone |
| diagnostyka | tak w przykładzie włącza DEBUG. Własne ustawienia dla każdego konta |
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

Przed wysłaniem zmiany baza zapisuje zamiar. Wstępny dowód z odpowiedzi zostaje w SQLite do ponownego odczytu. Po potwierdzeniu można od razu wybrać następną akcję. Przy utracie odpowiedzi system zachowuje zamiar i blokuje kolejne zmiany. Sprawdź konto i logi. Samo wznowienie nie potwierdzi operacji. Nie kasuj bazy i nie zmieniaj aliasu w celu ponowienia.

## Środowisko, diagnostyka i aktualizacja

Plik .env jest lokalny i ignorowany przez Git. [Wzór](.env.example) zawiera wszystkie wymagane klucze Compose. Używaj wpisów KEY=value bez spacji, cudzysłowów, podstawiania i komentarzy na końcu. Nie wpisuj haseł. Ścieżki względne liczone są od katalogu projektu.

| Zmienne | Zastosowanie |
|---|---|
| COMPOSE_PROJECT_NAME, ROC_VERSION | Nazwa instalacji i lokalny tag obrazu zgodny z VERSION |
| ROC_LOG_DIR, ROC_DATA_DIR | Katalogi na hoście. Domyślnie ./var/log i ./var/data. Przed zmianą katalogu danych zatrzymaj usługę i przenieś kompletną bazę |
| ROC_CONFIG, ROC_SECRETS | Ścieżki do ACC.ini i pliku Docker Secrets |
| ROC_UID, ROC_GID, ROC_MOUNT | Dedykowane identyfikatory procesu i punkt montowania w kontenerze |
| ROC_TZ, ROC_CONSOLE | Strefa IANA i kopia logów w Docker Logs. 1 włącza, 0 wyłącza kopię |
| ROC_LOG_BYTES, ROC_ARCHIVES, ROC_RETENTION_DAYS | Rotacja, liczba archiwów gzip i retencja w dniach |

Domyślny plik to `var/log/roc.log`. Poziomy to DIAGNOSTYKA, INFORMACJA, OSTRZEŻENIE, BŁĄD i BŁĄD KRYTYCZNY. Logi obejmują alias, świat, czynność, wynik, czasy, powody pominięcia i dane dotyczące danej operacji. Debugowanie nie wypisuje treści HTTP, haseł, cookies ani kodów bonusowych. Przed udostępnieniem sprawdź aliasy, identyfikatory i stan konta w logach. Surowy HAR, baza i kopie zapasowe mogą zawierać dane prywatne.

Przed aktualizacją zatrzymaj usługę i wykonaj chronioną kopię .env, ACC.ini, sekretów i całego ROC_DATA_DIR. Jeśli aktualizujesz starszy klon, zabezpiecz .env przed zmianą rewizji, ponieważ poprzednio był śledzony. Porównaj plik z .env.example, dodaj ROC_CONSOLE, ustaw ROC_VERSION zgodnie z VERSION, ponów instalację i wykonaj start. Migracje SQLite są automatyczne. Przy powrocie do starego wydania przywróć bazę z kopii.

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
