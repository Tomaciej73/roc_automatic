# RoCBot — stan projektu i dziennik prac

**Aktualizacja 2026-12-30** · Lokalnie **0.3.1** · Ostatnia wersja potwierdzona w logach VPS **0.2.0**

**Następny krok** — po aktualizacji VPS sprawdzić w trybie obserwacji, czy bot odnalazł istniejący profil i poprawnie liczy pracowników. W logach 0.2.0 odczyt stolicy się udał, lecz brakowało liczby pracowników.

● oznacza bieżący priorytet, ○ pozostałe obszary. Zaznaczenie `[x]` dotyczy dokładnie opisanego zakresu. Otwarte zadania mają `[ ]`. Testy lokalne i potwierdzenie na VPS są osobnymi pozycjami.

## ● P0 — uruchomienie, konta i diagnostyka

- [x] **VPS 0.2.0** — potwierdzono logowanie, 40 budynków, 34 wpisy produkcji i 695 definicji budynków.
- [x] **Lokalnie** — Compose buduje obraz z Dockerfile. Sprawdzono start, status, restart, trwałość danych i ręczne zatrzymanie.
- [x] **Lokalnie** — działają osobne sesje, kontrola świata i miasta, limity logowań, pauzy oraz harmonogram SQLite.
- [x] **Lokalnie** — migracja SQLite 4 zachowuje profil po zmianie sekcji, aliasu lub klucza hasła. Kilka pasujących historii wstrzymuje dane konto.
- [x] **Lokalnie** — konsola pokazuje kolorowe wpisy z kontem i światem, a JSONL zachowuje szczegóły zdarzeń. Diagnostyka rozróżnia brak danych i zero.
- [x] **Lokalnie** — 165 testów, Ruff oraz testy Docker Compose i init.d przeszły dla 0.3.1.
- [ ] **Wydanie** — potwierdzić, że wersja 0.3.1 wraz z nowymi plikami logowania i testów jest dostępna w repozytorium zdalnym.
- [ ] **VPS** — po zatrzymaniu usługi wykonać kopię katalogu danych, uruchomić aktualizację w obserwacji i sprawdzić wersję w logu startowym.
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
- [ ] Zebrać dane o czasie, ilości produktu, koszcie i obsadzie każdej receptury. Dla farmy wiejskiej poziomu 6 porównać opcje 2 min, 10 min i 1 h.
- [ ] Wdrożyć wybór receptury według czasu i ilości oraz sprawdzić, jak premie zmieniają rzeczywisty uzysk.
- [ ] Potwierdzić przydział pracowników na pustej farmie, uruchamianie kolejki, dodawanie drugiego zlecenia i reakcję na odmowę serwera.
- [ ] Ustalić gotowość, koszt i sposób odbioru produkcji ratusza, warsztatów oraz budynków ze skórkami.

## ○ P2 — budowa, badania, nagrody i kody

- [x] Odczyt budynków, technologii, wkładów, stanów zadań i indeksu nagrody dziennej. Lokalne reguły priorytetów i rezerw zasobów.
- [ ] Zweryfikować miejsce, koszty, wymagania, odmowę i ukończenie budowy oraz ulepszenia.
- [ ] Potwierdzić zmianę stanu badań i koszt bez klejnotów. W nagraniu odblokowanie technologii zmniejszyło saldo premium o 5.
- [ ] Rozróżnić nagrodę dostępną, odebraną i płatną. Sprawdzić postęp zadań oraz odpowiedzi dla kodów poprawnych, wykorzystanych i wygasłych.

## ○ P3 — szkolenie i bitwy

- [x] Odczyt typów oddziałów, dowódców i wybranych terminów. Lokalne reguły kwalifikacji i testy statystyk walk.
- [ ] Potwierdzić liczebność, limity, koszt szkolenia, straty i odbudowę oddziału.
- [ ] Ustalić dostępność dowódcy, czas oczekiwania, liczbę prób i sposób potwierdzenia wyniku każdego trybu bitwy.

## ○ P4 — handel, sojusz i wydarzenia

- [x] Odczyt liczby miejsc handlowych, produkcji sojuszu i terminów wydarzeń. Lokalne filtry ofert.
- [ ] Potwierdzić wolne miejsca, listę ofert, ważność, ceny, waluty, prowizję i rozliczenie transakcji.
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
| 2026-12-30 | 0.3.1 | Uporządkowano zadania P0–P5 i dodano dziennik. Oddzielono potwierdzenia z VPS od testów lokalnych. |
| 2026-12-30 | 0.3.1 | Uproszczono komunikaty i zmieniono rozpoznawanie profilu. Test migracji między obrazami 0.2.0 i 0.3.1 zachował jeden profil, termin, limit logowań i nierozliczoną operację z dowodem. |
| 2026-12-30 | 0.3.0 | Dodano aliasy, kolorową konsolę i JSONL. Lokalnie odtworzono problem z pracownikami po odblokowaniu handlu i poprawiono dekoder. Wynik na VPS pozostaje do sprawdzenia. |
| 2026-12-30 | 0.2.1 | Poprawiono lokalne budowanie obrazu. Sprawdzono `docker compose up -d` w osobnym projekcie z wyłączonymi kontami. |
| 2026-12-30 | 0.2.0 | Dodano synchronizację EU, harmonogram i obsługę wybranych operacji produkcji. Porównano trzy odbiory i trzy uzupełnienia kolejki z HAR. Log użytkownika potwierdził odczyt stolicy na VPS. |

## Materiały do dalszej pracy

[Procedury i wyniki testów](workflow.md) · [Kontrakt EU i ograniczenia](../docs/contract.md) · [Historia wydań](../CHANGELOG.md) · [Instrukcja uruchomienia](../README.md)

Do dziennika wpisuj wyłącznie zanonimizowane wyniki. Nie kopiuj haseł, sesji, tokenów ani surowych nagrań HAR do notatek lub testów.
