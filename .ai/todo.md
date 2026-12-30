# RoCBot — stan projektu i dziennik prac

**Aktualizacja 2026-12-30** · Lokalnie **0.5.0** · Ostatnia wersja potwierdzona w logach VPS **0.3.1**

**Następny krok** — sprawdzić na VPS w symulacji 0.5.0 trzy odbiory i uzyskać wyciąg z katalogu gry. Potrzebny jest pełny odczyt w trakcie incydentu i po jego zakończeniu. Nadal brakuje startu farmy wiejskiej 2/10/60 min, darmowego bonusu dziennego i polecenia rozpoczęcia budowy.

● oznacza bieżący priorytet, ○ pozostałe obszary. Zaznaczenie `[x]` dotyczy dokładnie opisanego zakresu. Otwarte zadania mają `[ ]`. Testy lokalne i potwierdzenie na VPS są osobnymi pozycjami.

## ● P0 — uruchomienie, konta i diagnostyka

- [x] **VPS 0.2.0** — potwierdzono logowanie, 40 budynków, 34 wpisy produkcji i 695 definicji budynków.
- [x] **Lokalnie** — Compose buduje obraz z Dockerfile. Sprawdzono start, status, restart, trwałość danych i ręczne zatrzymanie.
- [x] **Lokalnie** — działają osobne sesje, kontrola świata i miasta, limity logowań, pauzy oraz harmonogram SQLite.
- [x] **Lokalnie** — migracja SQLite 4 zachowuje profil po zmianie sekcji, aliasu lub klucza hasła. Kilka pasujących historii wstrzymuje dane konto.
- [x] **Lokalnie** — konsola pokazuje kolorowe wpisy z kontem i światem, a JSONL zachowuje szczegóły zdarzeń. Diagnostyka rozróżnia brak danych i zero.
- [x] **Lokalnie** — 165 testów, Ruff oraz testy Docker Compose i init.d przeszły dla 0.3.1.
- [x] **Wydanie 0.3.1** — w origin/main pod d20897c jest VERSION 0.3.1. Opis commita podaje 0.3.0.
- [x] **VPS 0.3.1** — odczyt stolicy, 40 budynków, 32 zlecenia, 7 farm, 1 wolny pracownik i 16 zajętych. Użytkownik pokazał też odrzucenie `moduły = ALL`.
- [x] **Lokalnie 0.4.0** — obsługa ALL, przełączniki TAK/NIE, numer wiersza i sekcja w diagnostyce, sprawdzanie lokalnego ACC.ini i powiązania z hasłem bez logowania.
- [x] **Lokalnie 0.4.0** — przygotowanie obrazu i kontrola ustawień przed wymianą kontenera. Błędna budowa i nieznany moduł w teście pozostawiły działający kontener.
- [x] **Lokalnie 0.4.0** — 192 testy w obrazie verify, Ruff i formatowanie. Sprawdzono pomyślną budowę brakującego tagu przy restarcie i trwałość bazy w odizolowanym projekcie Compose.
- [x] **Lokalnie 0.4.1** — pełny odczyt po logowaniu niezależnie od włączonych modułów, nowy startup co cykl i usuwanie starych ofert po utracie sesji. Sprawdzono 197 testów, Ruff i formatowanie w Dockerze.
- [x] **Lokalnie 0.5.0** — 207 testów w verify, Ruff, formatowanie, testy Compose i init.d. W kontenerze bez sieci sprawdzono prywatny ACC.ini i nowe nagranie. Nowe odbiory domyślnie wyłączone.
- [ ] **Wydanie 0.5.0** — potwierdzić publikację i sprawdzić `/etc/init.d/roc restart` na VPS.
- [ ] **VPS** — po zatrzymaniu usługi wykonać kopię katalogu danych, uruchomić aktualizację w symulacji i sprawdzić wersję w logu startowym.
- [ ] **VPS** — sprawdzić wpis `[Baza] Odnaleziono zapisany profil`, termin synchronizacji i liczbę nierozliczonych operacji w statusie.
- [ ] **VPS** — porównać `roster` i `queue` w `roc.jsonl` z widokiem gry z tej samej chwili. Przy braku danych sprawdzić `details.reason`.
- [ ] **VPS** — porównać dwa kolejne odczyty `startup` i `snapshot` w jednej sesji. Sprawdzić kompletność miasta, puste kolejki i zerowe salda.
- [ ] **Sesje** — ustalić, czy serwer zwraca jednoznaczny sygnał odróżniający wygaśnięcie sesji od przejęcia jej przez telefon. Sam HTTP 401 nie wystarcza.

## ○ P1 — pracownicy, zbiory i kolejki produkcji

- [x] Odczyt wolnych i zajętych pracowników, oddzielenie dodatkowej grupy po odblokowaniu handlu, rezerwy i prognoza zwolnienia.
- [x] Odczyt liczby miejsc, zleceń gotowych, trwających i oczekujących oraz czasu zakończenia bieżącego zlecenia.
- [x] Lokalny ranking uwzględnia zapasy, wagi, koszt, czas i wydajność na pracownika, gdy dostępne są dane o uzysku.
- [x] **HAR i testy lokalne** — odbiór wybranych monet, żywności i `iron_pendant`. Uzupełnienie farmy z 2 do 3 pozycji zachowuje recepturę i pracowników.
- [x] Zapis zamiaru przed wysłaniem, weryfikacja przy kolejnym odczycie, blokada ponowienia przy braku potwierdzenia oraz statystyki zbiorów za 1 h i 24 h.
- [ ] **EU** — potwierdzić niezależnym odczytem skutki odbioru i uzupełnienia kolejki. Zakres obsługiwany w kodzie dotyczy stolicy i klienta 1.153.0.
- [ ] Ustalić sposób rozliczenia operacji po utracie odpowiedzi bez powtórnego wysłania żądania.
- [x] **HAR i testy lokalne 0.4.0** — pusta farma domowa poziomu 6, 4 wolnych pracowników ponad rezerwę, zlecenia 120 min, kolejka 0→1→2→3. Start wymaga `start_pustych_farm = TAK`.
- [x] **Lokalnie** — filtrowanie i kolejność czasów, porównanie orientacyjnych plonów na godzinę oraz raport sald, receptur, czasów i potwierdzonych zbiorów.
- [x] **Diagnostyka** — puste farmy pokazują m.in. wymaganych pracowników, rezerwę, wyłączenie startu i brak potwierdzonego wariantu. W przekazanym stanie 5 wolnych osób przy rezerwie 2 nie wystarczy do przydzielenia 4.
- [x] **Lokalnie 0.4.1** — czas i obsada farm pochodzą z bieżącej kolejki. Dla pustej domowej wymagany jest aktywny wzorzec tego samego typu i poziomu. Plony z konfiguracji są wyłącznie porównaniem w DEBUG.
- [ ] **VPS** — sprawdzić zmiany poziomu, pracowników, pojemności, czasu i sald po ulepszeniu. Potrzebny odczyt parametrów pustej farmy, gdy w mieście nie ma żadnej czynnej farmy tego samego typu i poziomu.
- [ ] **Farma wiejska** — potwierdzić na osobnym nagraniu start od zera, czasy 2/10/60 min, przydział, zmianę receptury, koszt i zachowanie po odmowie. Start od zera potwierdzono dotychczas tylko dla farmy domowej.
- [x] **HAR 0.5.0** — trzy osobne anulowania pierwszej pozycji na farmie prowadzące do pustej kolejki. Potwierdzono sumę przyrostów salda monet z czterech odbiorów.
- [ ] Ustalić zasady zwrotu kosztów i ochrony gotowych wpisów przed ewentualnym anulowaniem. Brak automatycznego kasowania.
- [ ] Porównać rzeczywiste ilości dla pojedynczej produkcji z plonem opisanym w ACC.ini. Ustalić wpływ premii na ilość. Nie księgować prognoz.
- [ ] Ustalić gotowość, koszt i sposób odbioru produkcji ratusza, warsztatów oraz budynków ze skórkami.

## ○ P2 — budowa, badania, nagrody i kody

- [x] Odczyt budynków, technologii, wkładów, stanów zadań i indeksu nagrody dziennej. Lokalne reguły priorytetów i rezerw zasobów.
- [x] **HAR i testy 0.5.0** — zakończenie ulepszenia koszar piechoty z brązu do epoki minojskiej po terminie i zwolnieniu pracowników. Osobny przełącznik odbioru.
- [ ] Zweryfikować miejsce, koszty, wymagania, odmowę i rozpoczęcie budowy oraz ulepszenia. Brak żądania rozpoczęcia budowy w ostatnim HAR.
- [ ] Potwierdzić zmianę stanu badań i koszt bez klejnotów. W nagraniu odblokowanie technologii zmniejszyło saldo premium o 5.
- [x] Odczyt indeksu i czasu bonusu dziennego oraz liczby incydentów własnego miasta i pracowników po rezerwie.
- [ ] **Bonus dzienny** — potwierdzić dostępność, wybór darmowej opcji, żądanie `/game/daily-bonus/collect`, przyrost i stan po ponownym odczycie. Sprawdzić postęp zadań.
- [x] **Incydenty 0.5.0** — powiązano solve, sync i collect dla skrzyni. Rozpoznano cztery osoby na incydencie i ich zwolnienie po 120 s. Saldo wzrosło o 3 punkty badań.
- [ ] Ustalić wymagania i termin wygaśnięcia konkretnego incydentu przed wysłaniem załogi. Porównać startup przed rozwiązaniem, w trakcie oraz po odbiorze. Nie przenosić wymagań skrzyni na mamuta.
- [ ] **Kody bonusowe — wyszukiwanie** — dla każdego aktywnego świata z ACC.ini automatycznie wyszukiwać w internecie opublikowane kody, sprawdzać źródło, region i termin ważności oraz usuwać duplikaty.
- [ ] **Kody bonusowe — aktywacja** — po włączeniu modułu automatycznie wpisywać znalezione kody dla właściwego konta i serwera. Potwierdzić odpowiedzi dla kodu przyjętego, wykorzystanego, błędnego i wygasłego. Zapisywać wyniki w SQLite, ograniczyć próby i pomijać już sprawdzone kody.

## ○ P3 — szkolenie i bitwy

- [x] Odczyt typów oddziałów, dowódców i wybranych terminów. Lokalne reguły kwalifikacji i testy statystyk walk.
- [x] **HAR i testy 0.5.0** — trzy kolejki po dwa zlecenia, odczyt czasu, kosztów i obsady. Odbiór gotowych oddziałów po osobnym zezwoleniu, pełne rozliczenie na podstawie wpisów oddziałów po synchronizacji przetestowane syntetycznie.
- [x] Powiązano cztery etapy bitwy. Wynik przegranej pochodzi z opisu, nie naliczono statystyki za VoidResponse.
- [ ] Potwierdzić limity, cenę przed wyborem szkolenia, straty i odbudowę oddziału.
- [ ] Ustalić dostępność dowódcy, czas oczekiwania, liczbę prób i sposób potwierdzenia wyniku każdego trybu bitwy.

## ○ P4 — handel, sojusz i wydarzenia

- [x] Odczyt liczby miejsc handlowych, produkcji sojuszu i terminów wydarzeń. Lokalne filtry ofert.
- [x] **HAR i testy 0.5.0** — wolne miejsca i odbiór rozliczonej sprzedaży. W raporcie HAR powiązano zakup globalny z konkretną ofertą, ilością i spadkiem salda żetonów.
- [ ] Potwierdzić ceny przed zakupem, ważność, prowizję, odmowy i samodzielne wystawianie ofert.
- [ ] Sprawdzić wymagania i limity sojuszu oraz stan wkładu przed i po operacji.
- [ ] Ustalić zasady uczestnictwa, koszty i potwierdzenia odbioru nagród w wydarzeniach.

## ○ P5 — optymalizacja miasta

- [x] Odczyt ekspansji, progów premii i statycznej emisji kultury. Lokalne rekomendacje położenia, obrotu i zamiany budynków.
- [ ] Uzupełnić definicje `gamedesign`, modyfikatory dynamiczne, emisję ratusza i ograniczenia obrotu.
- [ ] Porównać szacowaną premię z rzeczywistą produkcją godzinową na poszczególnych poziomach. Przesuwanie budynków w grze pozostaje wyłączone.

## Dziennik prac

Najnowsze wpisy są u góry. Przy kolejnych pracach zapisz datę, wersję, zmianę, wynik sprawdzenia i ewentualną przeszkodę. Następny krok utrzymuj na początku pliku.

| Data | Wersja | Zmiana i wynik |
|---|---|---|
| 2026-12-30 | 0.5.0 | Przeanalizowano nowe nagranie z 18:25, 152 wpisy gry. Dodano trzy opcjonalne odbiory, obsadę incydentów, analizator HAR i wyciąg z gamedesign. Przeszło 207 testów, Compose i init.d. Bez logowania do gry i bez publikacji. Pozostaje test w symulacji na VPS. |
| 2026-12-30 | 0.4.1 | Odświeżanie wszystkich obsługiwanych danych przy każdym logowaniu. Po zmianie poziomu bot odczytuje aktualną obsadę, czas i pojemność. Testy symulowały ulepszenie oraz wygaśnięcie sesji. W obu kopiach nagrania odtworzono start i dwa uzupełnienia. Testy Compose i init.d przeszły. Obraz 0.4.1 zweryfikował lokalny ACC.ini bez sieci. Pozostaje weryfikacja na VPS. |
| 2026-12-30 | 0.4.0 | Przeszły 192 testy Docker verify, Ruff i formatowanie. Przeszedł test Compose i init.d z budową brakującego obrazu z Dockerfile. Walidator w obrazie rocbot:0.4.0 przy wyłączonej sieci zwrócił kod 0 dla lokalnego ACC.ini i pliku haseł. Dopisano powody pominięcia pustych farm i sprawdzono je na danych z HAR. Do sprawdzenia na VPS w symulacji. |
| 2026-12-30 | 0.4.0 | Poprawiono start i restart init.d oraz diagnostykę konfiguracji. Przepisano przykład i prywatny ACC.ini na przełączniki. Porównano oba HAR, sprawdzono produkcję domową od pustej kolejki i rozdzielono prognozę od potwierdzonego zysku. Brak danych dla rozwiązania incydentu, odbioru bonusu i startu farmy wiejskiej. |
| 2026-12-30 | 0.3.1 | Uporządkowano zadania P0–P5 i dodano dziennik. Oddzielono potwierdzenia z VPS od testów lokalnych. |
| 2026-12-30 | 0.3.1 | Uproszczono komunikaty i zmieniono rozpoznawanie profilu. Test migracji między obrazami 0.2.0 i 0.3.1 zachował jeden profil, termin, limit logowań i nierozliczoną operację z dowodem. |
| 2026-12-30 | 0.3.0 | Dodano aliasy, kolorową konsolę i JSONL. Lokalnie odtworzono problem z pracownikami po odblokowaniu handlu i poprawiono dekoder. Wynik na VPS pozostaje do sprawdzenia. |
| 2026-12-30 | 0.2.1 | Poprawiono lokalne budowanie obrazu. Sprawdzono `docker compose up -d` w osobnym projekcie z wyłączonymi kontami. |
| 2026-12-30 | 0.2.0 | Dodano synchronizację EU, harmonogram i obsługę wybranych operacji produkcji. Porównano trzy odbiory i trzy uzupełnienia kolejki z HAR. Log użytkownika potwierdził odczyt stolicy na VPS. |

## Materiały do dalszej pracy

[Procedury i wyniki testów](workflow.md) · [Kontrakt EU i ograniczenia](../docs/contract.md) · [Historia wydań](../CHANGELOG.md) · [Instrukcja uruchomienia](../README.md)

Do dziennika wpisuj wyłącznie zanonimizowane wyniki. Nie kopiuj haseł, sesji, tokenów ani surowych nagrań HAR do notatek lub testów.
