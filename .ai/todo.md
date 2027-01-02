# RoCBot — stan projektu i dziennik prac

**Aktualizacja 2027-01-02** · Lokalnie **0.16.3** na `main` · Ostatnia wersja rozpoznana na zrzucie z VPS **0.6.0**

**Następny krok** — wdrożyć 0.16.3 na VPS, wcześniej wpisać właściwe hasło do pliku sekretów, z dotychczasową bazą. Sprawdzić pierwsze szkolenie i uzupełnienie oddziału oraz zbiór monet ze wszystkich domów. Sprawdzić `nierozliczone`, pierwszy odbiór bonusu dziennego po 13:00, start farmy z dekoracją i zgodność `roster` z grą. Potem rozpoczynanie ulepszeń, najpierw w symulacji.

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
- [x] **Wydanie 0.5.0** — lokalny origin/main pod 168a2a8 zawiera VERSION 0.5.0. Opis commita podaje 0.4.1. Start 0.5.0 w logu VPS o 21:52:12.
- [x] **VPS 0.5.0** — odnaleziono zapisany profil, aktywnych 14 modułów, tryb symulacji. Trzy pełne odczyty w jednej sesji i trzy symulacje zbioru żywności. Brak zapisów w grze w tym fragmencie.
- [x] **VPS 0.5.0** — w JSONL znaleziono wyciąg z katalogu. Zawiera pięć definicji budynków i jedną definicję incydentu. Zanonimizowane koszty szkolenia wymagają osobnego sprawdzenia.
- [x] **Lokalnie 0.6.0** — po konflikcie i wygaśnięciu sesji bot ponownie loguje się po skonfigurowanej zwłoce. Limit godzinowy odkłada próbę. Zero nadal wymaga ręcznego wznowienia.
- [x] **Migracja 0.5.0 → 0.6.0** — dwa lokalne obrazy bez sieci, testowa baza z pauzą po konflikcie. Przywrócono termin względem czasu błędu, zachowano limit i nierozliczony zamiar. W teście HTTP po utracie sesji rozliczono zapis bez jego powtórzenia.
- [x] **Lokalnie 0.6.0** — 224 testy w Dockerze, Ruff, formatowanie, testy Compose i init.d. W obrazie bez sieci zweryfikowano prywatny ACC.ini i nowe nagranie.
- [x] **Lokalnie 0.6.1** — 240 testów w Dockerze, 206 na Windows, Ruff, formatowanie, testy Compose i init.d. Sprawdzono prywatny ACC.ini i nowe nagranie w obrazie bez sieci.
- [x] **Lokalnie 0.6.1** — grupowanie komunikatów o rezerwie według celu i wymaganej obsady. W teście 12 wariantów z czterech farm daje jeden wpis.
- [x] **Protokół 0.7.0** — z klienta 1.153.0 odzyskano 93 pliki .proto, 1113 wiadomości, 263 operacje i 69 kodów odmowy. Numery 3383 pól zgadzają się ze stałymi w kodzie klienta. Opis w [protocol.md](../docs/protocol.md).
- [x] **HAR 0.7.0** — dekoder `python -m rocbot.protocol.har` odczytuje trzy nagrania z nazwami pól i bez danych spoza schematu. Kod bota używa nazw zamiast numerów.
- [x] **Lokalnie 0.7.0** — utrata sesji, HTTP 408 i 417, chwilowe odmowy, brak odpowiedzi i odpowiedź niezgodna ze zleceniem nie zatrzymują konta na stałe. Powód odmowy i typy wiadomości trafiają do logu z nazwami ze schematu. Nieoczekiwany wydatek nadal zatrzymuje konto.
- [x] **Lokalnie 0.7.0** — obsada z najnowszej listy w odpowiedzi, dekoracje poza kolejką budynku, gotowość według serwera i czas niepełnego oddziału.
- [x] **Lokalnie 0.7.0** — 373 testy w Dockerze, 339 na Windows, Ruff, formatowanie, testy Compose i init.d na czystej kopii. Format ACC.ini bez zmian, prywatnego pliku nie sprawdzano.
- [ ] **VPS** — sprawdzić wznowienie po konflikcie sesji, liczbę nierozliczonych operacji w statusie, wykonanie kopii danych oraz restart przez init.d.
- [ ] **VPS 0.7.0** — zebrać z logu nazwy kodów odmowy i statusy HTTP. Z VPS znamy tylko kod 555876709, a w nagraniach nie ma żadnej odmowy. Nieznany kod przy zapisie zatrzymuje konto. Po poznaniu kodów zdecydować, które mogą go nie zatrzymywać.
- [ ] **VPS** — sprawdzić w symulacji trzy nowe odbiory przy spełnionych warunkach i włączonych zezwoleniach.
- [ ] **VPS** — porównać `roster` i `queue` w `roc.jsonl` z widokiem gry z tej samej chwili. Przy braku danych sprawdzić `details.reason`.
- [x] **VPS** — porównano trzy odczyty startup i snapshot w 0.5.0. Liczba budynków i zleceń była stabilna, a na jednej farmie przybyła gotowa produkcja. Rozpoznano puste kolejki.
- [x] **Salda** — jawne zero nie występuje, bo protokół pomija wartości domyślne. Wpis bez kwoty oznacza zero i tak czyta go 0.7.0.
- [x] **Sesje** — protokół nie odróżnia wygaśnięcia sesji od przejęcia jej przez telefon. Klient ma jedno okno dla HTTP 417 i kodu 555876709. Bot w obu przypadkach odczekuje `wznowienie_sesji_po`.

## ○ P1 — pracownicy, zbiory i kolejki produkcji

- [x] Odczyt wolnych i zajętych pracowników, oddzielenie dodatkowej grupy po odblokowaniu handlu, rezerwy i prognoza zwolnienia.
- [x] Odczyt liczby miejsc, zleceń gotowych, trwających i oczekujących oraz czasu zakończenia bieżącego zlecenia.
- [x] Lokalny ranking uwzględnia zapasy, wagi, koszt, czas i wydajność na pracownika, gdy dostępne są dane o uzysku.
- [x] **HAR i testy lokalne** — odbiór wybranych monet, żywności i `iron_pendant`. Uzupełnienie farmy z 2 do 3 pozycji zachowuje recepturę i pracowników.
- [x] Zapis zamiaru przed wysłaniem, weryfikacja przy kolejnym odczycie, blokada ponowienia przy braku potwierdzenia oraz statystyki zbiorów za 1 h i 24 h.
- [ ] **EU** — potwierdzić niezależnym odczytem skutki odbioru i uzupełnienia kolejki. Zakres obsługiwany w kodzie dotyczy stolicy i klienta 1.153.0.
- [x] **Lokalnie** — rozliczenie wszystkich operacji po utracie odpowiedzi bez powtórnego wysłania żądania. Po 300 s decyduje pełny odczyt: odrzucono albo wynik nieznany bez zysku. Potem konto pracuje dalej.
- [ ] **Decyzja** — czy darmowe odbiory, których serwer na pewno nie wykonał, planować ponownie w tym samym stanie miasta. Teraz czekają na zmianę stanu, więc np. monety może trzeba będzie raz odebrać ręcznie.
- [x] **HAR i testy lokalne 0.4.0** — pusta farma domowa poziomu 6, 4 wolnych pracowników ponad rezerwę, zlecenia 120 min, kolejka 0→1→2→3. Start wymaga `start_pustych_farm = TAK`.
- [x] **Lokalnie** — filtrowanie i kolejność czasów, porównanie orientacyjnych plonów na godzinę oraz raport sald, receptur, czasów i potwierdzonych zbiorów.
- [x] **Diagnostyka** — puste farmy pokazują m.in. wymaganych pracowników, rezerwę, wyłączenie startu i brak potwierdzonego wariantu. W przekazanym stanie 5 wolnych osób przy rezerwie 2 nie wystarczy do przydzielenia 4.
- [x] **Lokalnie 0.4.1** — czas i obsada farm pochodzą z bieżącej kolejki. Dla pustej domowej wymagany jest aktywny wzorzec tego samego typu i poziomu. Plony z konfiguracji są wyłącznie porównaniem w DEBUG.
- [ ] **VPS** — sprawdzić zmiany poziomu, pracowników, pojemności, czasu i sald po ulepszeniu. Potrzebny odczyt parametrów pustej farmy, gdy w mieście nie ma żadnej czynnej farmy tego samego typu i poziomu.
- [x] **Lokalnie 0.6.0** — odczyt receptur, poziomu, czasu, obsady i plonu bazowego farm domowych i wiejskich z katalogu. Wybór według czasu, wydajności i rezerw. Testowano start bez czynnego wzorca, uzupełnianie, odbiór i zmianę poziomu. Rozpoznano zajętych przy cudzie świata, odbiór Stonehenge i zbiór bransolet.
- [x] **Zrzut VPS 0.6.0** — odczyt receptur i obsady farm na poziomach 6 i 7. Uzupełnienie czynnej farmy o 60 min przy zerowym dodatkowym przydziale potwierdzone po następnym startup. Zgodnie z konfiguracją 4 wolnych i rezerwa 2 nie pozwoliły przydzielić kolejnych 4 osób.
- [x] **HAR 2027-01-02** — start pustej farmy wiejskiej poziomu 7. Jedno żądanie zawiera trzy zlecenia po 60 min z tymi samymi 4 pracownikami. Receptura, czas i pola zgadzają się z żądaniem, które układa bot.
- [x] **Lokalnie 0.8.0** — farmy z dekoracją. Żądanie bota zgadza się z nagranym startem takiej farmy w recepturze, czasie i obsadzie.
- [ ] **Farma wiejska** — potwierdzić na osobnym nagraniu start od zera, czasy 2/10/60 min, przydział, zmianę receptury, koszt i zachowanie po odmowie. Start od zera potwierdzono dotychczas tylko dla farmy domowej.
- [x] **HAR 0.5.0** — trzy osobne anulowania pierwszej pozycji na farmie prowadzące do pustej kolejki. Potwierdzono sumę przyrostów salda monet z czterech odbiorów.
- [ ] Ustalić zasady zwrotu kosztów i ochrony gotowych wpisów przed ewentualnym anulowaniem. Brak automatycznego kasowania. `ProductionCancelRequest` nie zawiera kwoty, więc potrzebne jest nagranie anulowania płatnej produkcji.
- [x] **HAR** — plon farmy to ilość z katalogu powiększona o premię za osiągnięty próg kultury. Dwie farmy wiejskie poziomu 6 dały 11 200 żywności, czyli 3200 z premią 100% i 3200 z premią 50%. Prognoz nadal nie księgujemy.
- [x] **HAR** — koszt warsztatu schodzi z salda przy dodaniu do kolejki. Zlecenie rzemieślnika kosztowało 2100 monet i 1300 żywności, a kamieniarza 1000 i 650.
- [ ] Ustalić odbiór produkcji ratusza i dekoracji. Gotowość podaje `is_complete`, a produkcja dekoracji ma źródło CUSTOMIZATION. Brakuje nagrania odbioru. Same skórki nie wpływają na produkcję.

## ○ P2 — budowa, badania, nagrody i kody

- [x] Odczyt budynków, technologii, wkładów, stanów zadań i indeksu nagrody dziennej. Lokalne reguły priorytetów i rezerw zasobów.
- [x] **HAR i testy 0.5.0** — zakończenie ulepszenia koszar piechoty z brązu do epoki minojskiej po terminie i zwolnieniu pracowników. Osobny przełącznik odbioru.
- [ ] Zweryfikować miejsce, koszty, wymagania, odmowę i rozpoczęcie budowy oraz ulepszenia. Pola `StartConstructionRequest` i `StartUpgradeRequest` są znane ze schematu. Nagrano start ulepszenia domu: żądanie podaje budynek, czas i pracowników, a koszt schodzi od razu. Żywność, towary, obsada i czas 2100 s zgadzają się z katalogiem. Monet ubyło 5579 przy cenie 5600, przyczyna różnicy nie jest znana. Towary w katalogu mają nazwy zależne od epoki (`DYN|MinoanEra_Good1`), trzeba je powiązać z zasobami konta.
- [ ] Potwierdzić zmianę stanu badań i koszt bez klejnotów. W nagraniu odblokowanie technologii zmniejszyło saldo premium o 5. Klejnoty mają w żądaniach osobne pole `invested_premium`, więc zlecenie bez nich powinno mieć tam zero.
- [x] Odczyt indeksu i czasu bonusu dziennego oraz liczby incydentów własnego miasta i pracowników po rezerwie.
- [x] **Lokalnie 0.6.0** — odbiór ulepszenia farmy wiejskiej 6→7 i planowanie odczytu po 24 h od czasu z DailyBonusPush. Termin jest prognozą.
- [x] **Lokalnie 0.7.0** — termin bonusu wynika z godziny resetu, a nie z 24 h od odbioru. Zimą to 13:00 w Polsce, latem 14:00.
- [x] **Lokalnie 0.8.0** — odbiór darmowego bonusu dziennego po osobnym zezwoleniu. Żądanie jest identyczne z nagranym.
- [ ] **Bonus dzienny na VPS** — potwierdzić dostępność, żądanie `/game/daily-bonus/collect`, przyrost i stan po ponownym odczycie. Sprawdzić postęp zadań. Żądanie z `pelne1.har` potwierdza, że odbiór podaje tylko numer bonusu i czas, a odpowiedź to DailyBonusPush. Jej treść jest uszkodzona, ale kolejny startup w `pelne2.har` pokazuje ten sam numer bonusu, licznik 11 i czas ostatniego odbioru równy czasowi z żądania. Przyrost nagrody nie jest zmierzony, a płatne jest osobne `/game/daily-bonus/purchase-progress`.
- [x] **Incydenty 0.5.0** — powiązano solve, sync i collect dla skrzyni. Rozpoznano cztery osoby na incydencie i ich zwolnienie po 120 s. Saldo wzrosło o 3 punkty badań. Nagrodą był 1 punkt, a 2 odnowiły się w tym czasie.
- [ ] Ustalić wymagania i termin wygaśnięcia konkretnego incydentu przed wysłaniem załogi. Porównać startup przed rozwiązaniem, w trakcie oraz po odbiorze. Nie przenosić wymagań skrzyni na mamuta. Wymagania i czas trwania są w katalogu, którego dotąd nie nagrano w całości.
- [ ] **Kody bonusowe — wyszukiwanie** — dla każdego aktywnego świata z ACC.ini automatycznie wyszukiwać w internecie opublikowane kody, sprawdzać źródło, region i termin ważności oraz usuwać duplikaty.
- [ ] **Kody bonusowe — aktywacja** — po włączeniu modułu automatycznie wpisywać znalezione kody dla właściwego konta i serwera. Potwierdzić odpowiedzi dla kodu przyjętego, wykorzystanego, błędnego i wygasłego. Zapisywać wyniki w SQLite, ograniczyć próby i pomijać już sprawdzone kody. Schemat zawiera `/game/voucher/redeem` i jeden kod odmowy, VOUCHER_NOT_FOUND 55976478.

## ○ P3 — szkolenie i bitwy

- [x] Odczyt typów oddziałów, dowódców i wybranych terminów. Lokalne reguły kwalifikacji i testy statystyk walk.
- [x] **HAR i testy 0.5.0** — trzy kolejki po dwa zlecenia, odczyt czasu, kosztów i obsady. Odbiór gotowych oddziałów po osobnym zezwoleniu, pełne rozliczenie na podstawie wpisów oddziałów po synchronizacji przetestowane syntetycznie.
- [x] Powiązano cztery etapy bitwy. Od 0.7.0 raport HAR bierze wynik i straty z `CompleteBattleWaveRequest`. W nagraniu to przegrana i 8 straconych jednostek.
- [x] **HAR i testy 0.6.0** — odczyt ilości 12+10 piechoty, 1 łucznika oraz 4+4 kawalerii, przyrost oddziału 7→8 i wycena symulacji. Osobny przełącznik startu pełnych oddziałów w pustych koszarach piechoty i kawalerii, limity, rezerwy i rozliczenie żądania.
- [x] **Zrzut VPS 0.6.0** — przy dwóch gotowych pozycjach piechoty minojskiej 12 + 11 odpowiedź HTTP 200 nie spełniała warunku liczby lub typu wiadomości. Wiersz 352 w collections.py. Brak danych, który typ się różnił i jaki był końcowy stan oddziałów.
- [x] **Lokalnie 0.6.1** — uwzględniono dodatkowe komunikaty postępu i sumowanie nagród. Przy nieznanej odpowiedzi weryfikacja według stanu koszar. Przejście między obrazami z tą samą testową bazą rozliczyło +23 dokładnie raz po odczycie, bez powtórnego wysyłania odbioru.
- [ ] **VPS 0.6.1 lub 0.7.0** — sprawdzić odtworzenie i rozliczenie rzeczywistego odbioru z 09:29:47 oraz licznik nierozliczonych operacji.
- [ ] **VPS** — porównać z grą ilości, obsadę i ceny z katalogu. Eksport z 0.5.0 miał ukryte kwoty, od 0.7.0 `python -m rocbot.catalog` je pokazuje.
- [x] **Lokalnie 0.9.0** — częściowe uzupełnienia i wszystkie rodzaje wojsk w trybie wykonania, decyzja właściciela. Wszystkie 6 nagranych szkoleń odtworzono co do składu, ceny i żądania. Wpływ premii kultury na cenę nadal nieznany.
- [ ] Potwierdzić limity, cenę przed wyborem szkolenia i odbudowę oddziału po stratach.
- [ ] Ustalić dostępność dowódcy, czas oczekiwania, liczbę prób i sposób potwierdzenia wyniku każdego trybu bitwy. W nagranej bitwie wynik podał klient, a serwer odesłał samo potwierdzenie.

## ○ P4 — handel, sojusz i wydarzenia

- [x] Odczyt liczby miejsc handlowych, produkcji sojuszu i terminów wydarzeń. Lokalne filtry ofert.
- [x] **HAR i testy 0.5.0** — wolne miejsca i odbiór rozliczonej sprzedaży. W raporcie HAR powiązano zakup globalny z konkretną ofertą, ilością i spadkiem salda żetonów.
- [x] **HAR 0.6.0** — powiązano dwie oferty po 20 wisiorków z akceptacją oraz osobnymi odbiorami po 300 żetonów. Raport nie gubi drugiej sprzedaży.
- [x] **Lokalnie 0.7.0** — odbiór zapłaty obejmuje także oferty widoczne tylko dla sojuszu.
- [ ] Potwierdzić ceny przed zakupem, ważność, prowizję, odmowy i samodzielne wystawianie ofert.
- [ ] Sprawdzić wymagania i limity sojuszu oraz stan wkładu przed i po operacji.
- [ ] Ustalić zasady uczestnictwa, koszty i potwierdzenia odbioru nagród w wydarzeniach.

## ○ P5 — optymalizacja miasta

- [x] Odczyt ekspansji, progów premii i statycznej emisji kultury. Lokalne rekomendacje położenia, obrotu i zamiany budynków.
- [ ] Uzupełnić definicje `gamedesign`, modyfikatory dynamiczne, emisję ratusza i ograniczenia obrotu. Wskazówki nie rozróżniają jeszcze lądu, wody i portu.
- [ ] Porównać szacowaną premię z rzeczywistą produkcją godzinową na poszczególnych poziomach. Przesuwanie budynków w grze pozostaje wyłączone.

## ○ Uwagi z przeglądu 0.7.0

Zauważone przy porównaniu kodu ze schematem. Zachowanie bota w tych miejscach pozostało bez zmian.

- [ ] **Limit logowań** — gdy nie ma sesji, `limit_logowań` nieudanych cykli z rzędu zatrzymuje konto na stałe. Przy wartości 3 wystarcza około 3 min przerwy serwera. Błędna konfiguracja też zwiększa ten licznik.
- [ ] **Sesja po logowaniu** — chwilowy błąd pierwszego odczytu usuwa nową sesję i zużywa kolejne logowanie.
- [ ] **Katalog** — po jednej odmowie `gamedesign` bot do następnego logowania nie ma receptur ani obsady.
- [ ] **Zapis zamiaru** — zamiar powstaje przed odczekaniem `minimalny_odstęp`. Zatrzymanie bota w tej przerwie zostawia zlecenie, którego nie wysłano. Rozliczy je dopiero późniejszy odczyt.
- [ ] **HTTP 403** — klient traktuje go jak 401, bot jako blokadę dostępu. Na razie nie wiadomo, kiedy serwer go zwraca.
- [x] **Awans epoki** — od 0.9.0 budynki i jednostki stolicy rozpoznaje katalog gry.
- [ ] **Przyspieszenia** — bot wymaga czasu produkcji równego katalogowi. Nie wiadomo, czy aktywne przyspieszenie zmienia to pole.
- [ ] **Incydenty** — serwer tworzy incydent dopiero po zapytaniu klienta, więc zero nie oznacza, że żaden nie czeka. Bot nie pokazuje też etapu incydentu.
- [ ] **Zadania** — odczyt postępu miesza zadania ukończone z bieżącymi. Żadna decyzja od niego nie zależy.

## Dziennik prac

Najnowsze wpisy są u góry. Przy kolejnych pracach zapisz datę, wersję, zmianę, wynik sprawdzenia i ewentualną przeszkodę. Następny krok utrzymuj na początku pliku.

| Data | Wersja | Zmiana i wynik |
|---|---|---|
| 2027-01-02 | 0.16.3 | Log z VPS od 19:59 do 21:05, dwa konta. Potwierdzone na żywo: wystawienie dwóch ofert, start ulepszeń, szkolenie i odbiór wojska, podział 23 osób. Poprawiono potwierdzanie zapłaty (miejsce odpoczywa, ale jest puste) i odbioru koszar (dodatkowe UnitSquadDTO) oraz bezczynność 3 osób. |
| 2027-01-02 | 0.16.2 | Log z VPS, drugie konto: 23 wolne osoby i puste farmy. Produkcja czekała na szkolenie, a moduł wojska nie dochodził do głosu, bo odmowa odblokowania badania przerywała cykl. Badanie wymaga zdobytego regionu (`finish.requirements` w katalogu). Odbiór nagrody za incydent potwierdzony na żywo. |
| 2027-01-02 | 0.16.1 | Filtr sekretów ukrywał `trade_tokens` w statystykach i handlu. Wyjątek obejmuje tylko nazwy surowców z katalogu gry. |
| 2027-01-02 | 0.16.0 | Handel według braków i nadwyżek. Na koncie testowym kupiono 100 szt. za 1500 żetonów, zgodnie z katalogiem. Pierwsza próba sprzedaży odrzucona, bo miejsca odpoczywały po poprzedniej zapłacie. Bot rozpoznaje to teraz po handlarzach. |
| 2027-01-02 | 0.15.0 | Automatyczne porównanie formatu nowej wersji gry. Adresy plików klienta podaje strona gry, bez nagrania. Na plikach 1.153.0 wynik to brak zmian, zmiany sprawdzono na zmodyfikowanym schemacie. Prawdziwej aktualizacji gry jeszcze nie było. Dalej: odbiór zadań fabularnych, wymaga nagrania. |
| 2027-01-02 | 0.14.1 | Stały tag `latest` z numerem wydania w komentarzu .env.example. Kod bota bez zmian. Sprawdzono budowę, wykrycie zmiany kodu i test Compose z init.d. |
| 2027-01-02 | 0.14.0 | Osobny plik ustawień i hasła dla każdego konta w katalogach `konta` i `secrets`. Starszy układ z ACC.ini nadal działa. Sprawdzono testami w Dockerze oraz testem Compose i init.d. Do potwierdzenia na VPS: uprawnienia nowych plików i dwa konta naraz. |
| 2027-01-02 | 0.13.1 | Zrzut z VPS pokazał farmy z kolejką 3×60 min, które bot uzupełniałby bez końca, choć 10 min daje więcej na godzinę. Kolejki przechodzą teraz na najlepszy czas i najlepszą farmę. Sprawdzono testami i symulacją, bez próby na żywo. |
| 2027-01-02 | 0.13.0 | Zapotrzebowanie na towary obejmuje wojsko, ulepszenia i cztery kroki badań. Ludzie przechodzą z mniej pilnych kolejek do brakującego towaru. Nowa wersja gry zatrzymuje konto z jasnym komunikatem. Poprawiono mylące komunikaty. Przeszło 448 testów w Dockerze, symulacja miasta, odtworzenie nagrania oraz test Compose i init.d. Bez próby na żywo. Później: eventy, sojusz i nagrody z bitew. |
| 2027-01-02 | 0.12.1 | Log z VPS: obraz 0.12.0 zawierał kod 0.8.0, bo powstał przed aktualizacją plików i był używany ponownie. Ten sam błąd odtworzono lokalnie na kodzie 0.8.0. Dodano kontrolę wersji i kodu obrazu. Nazwa sekcji konta zastąpiła klucz_hasła i alias_logów. 442 testy w Dockerze, Compose i init.d. |
| 2027-01-02 | 0.12.0 | Dodano kolejkę punktów badań i wpłatę w cud świata. Żądanie identyczne z nagranym, na żywo niesprawdzone. Start ulepszenia cudu po zebraniu skrzyń pozostaje ręczny. Testy w Dockerze, Compose, init.d i ACC.ini offline przeszły. |
| 2027-01-02 | 0.11.0 | Badania, incydenty, kolejka jednym żądaniem, odczyt co 5–10 min, odporność na odmowy i błędy. Próba na żywo na koncie testowym za zgodą właściciela: wpłata punktów badań, cztery odbiory, uzupełnienie i start farm oraz warsztatów po 2 i 3 zlecenia, odbiór ulepszonego domu i szkolenie łuczników. Odebrano też 7 wyszkolonych łuczników, wszystkie koszary są pełne. 13 z 13 zapisów potwierdzono, bez odmów i błędów. Nie sprawdzono na żywo: odblokowania technologii, incydentu, startu ulepszenia, zadań dziennych. 424 testy w Dockerze, Compose, init.d. |
| 2027-01-02 | 0.10.0 | Dodano automatyczny podział ludzi, warsztaty, start ulepszeń i zadania dzienne. Start ulepszenia i odbiór zadania są identyczne z nagraniami. Symulacja doby na mieście z nagrania: brakujące wojsko po 15 min, ulepszenie, ciągła produkcja, bez błędów. Kolejne ulepszenia blokują badania, więc następne są badania, incydenty i zadania fabularne. Testy w Dockerze, Compose, init.d i ACC.ini offline przeszły. Wdrożenie na VPS otwarte. |
| 2027-01-02 | 0.9.0 | Zastąpiono listy nazw w kodzie katalogiem gry. Dodano szkolenie od zera i uzupełnianie w trybie wykonania oraz limit wydatków AUTO. Na obecnym mieście z nagrania bot rozpoznaje wszystkie domy, farmy, warsztaty i koszary. Zlecanie pracy warsztatom pozostaje nieobsługiwane. Przeszły 402 testy w Dockerze, Ruff, testy Compose i init.d. Prywatny ACC.ini sprawdzono w obrazie bez sieci. Wdrożenie na VPS otwarte. |
| 2027-01-02 | 0.8.0 | Dodano odbiór bonusu dziennego i obsługę farm z dekoracją. Oba żądania porównano z nagraniami. Przeszło 388 testów w Dockerze, Ruff, testy Compose i init.d. Prywatny ACC.ini sprawdzono w obrazie bez sieci. Scalono `feature/rea-claude` do `main`. Otwarte: wdrożenie i potwierdzenie na VPS. |
| 2027-01-02 | 0.7.0 | Odczytano `pelne2.har` z całymi odpowiedziami i, za zgodą właściciela, jednorazowo pobrano pełny katalog przez konto testowe. Tylko odczyty, bez zmian w grze. Katalog ma 695 budynków i mieści się w schemacie bez nieznanych pól. Czasy, obsada i ceny farm, koszar oraz dwóch warsztatów zgadzają się z nagraniami. Nagrano start pustej farmy wiejskiej, rozpoczęcie ulepszenia i sześć anulowań. Kod bota bez zmian. |
| 2027-01-02 | 0.7.0 | Odczytano `pelne1.har` z Edge 149. Żądania są całe: odbiór bonusu dziennego, sześć uzupełnień farm wiejskich po awansie epoki, wystawienie dwóch ofert, wkład w cud i zestawy do wyboru. Potwierdzono dekodowanie ramek STOMP. Przeglądarka uszkodziła 34 odpowiedzi i nie zachowała katalogu, więc skutków operacji i cen nie da się z tego pliku potwierdzić. Dekoder zgłasza takie wpisy, a instrukcja nagrywania jest poprawiona. Brak startu pustej farmy wiejskiej i startu ulepszenia. |
| 2026-12-31 | 0.7.0 | Odzyskano schemat protokołu z klienta 1.153.0 i dodano dekoder HAR. Poprawiono znaczenie odmów, sesji, obsady, sald, gotowości i terminu bonusu. Utracone odpowiedzi rozlicza stan miasta, bez ponownego wysłania. Po samej zamianie numerów na nazwy raporty z trzech nagrań były identyczne z wersją 0.6.1. Trzy rundy niezależnego przeglądu dały 32 uwagi, potwierdzono 30 i wszystkie poprawiono. Przeszły 373 testy w Dockerze, 339 na Windows, Ruff, testy Compose i init.d na czystej kopii z wyłączonymi kontami. Praca jest na gałęzi `feature/rea-claude`, bez publikacji, logowania do gry i wdrożenia. Otwarte: `pelne.har`, test na VPS i uwagi z przeglądu. |
| 2026-12-31 | 0.6.1 | Zrzut z VPS ujawnił pauzę po odbiorze wojska i wielokrotne komunikaty o braku obsady. Dodano sprawdzenie poprzednich zleceń i rzeczywistego przyrostu po nowym odczycie, automatyczny powrót ze wskazanej pauzy i grupowanie pominięć. Sprawdzono dwa lokalne obrazy, 240 testów Docker, Compose i init.d. Stan oddziałów na VPS wymaga potwierdzenia. |
| 2026-12-31 | 0.6.0 | Porównano MFBot i obsługę utraty sesji. Dodano automatyczne wznowienie, bieżące receptury, obsadę i plony, szkolenie, dodatkowe odbiory i prognozę dzienną. Zweryfikowano nowe2.har oraz poprzednie nagrania, 224 testy Docker, Compose i init.d, przejście między obrazami oraz konfigurację offline. Brak publikacji, logowania do gry i wdrożenia na VPS. Do weryfikacji na VPS w symulacji pozostają przede wszystkim ceny i parametry produkcji. |
| 2026-12-31 | 0.5.0 | Porównano 329 wpisów JSONL i 388 wierszy tekstowych z 30 grudnia. Po trzech cyklach symulacji o 22:04:08 nastąpiła odpowiedź HTTP 202 i pauza session_taken. Dwa testy zachowania sesji i próba wznowienia na tymczasowej bazie przeszły. Na VPS trzeba potwierdzić bieżący status. |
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

[Procedury i wyniki testów](workflow.md) · [Protokół gry i nagrywanie HAR](../docs/protocol.md) · [Kontrakt EU i ograniczenia](../docs/contract.md) · [Historia wydań](../CHANGELOG.md) · [Instrukcja uruchomienia](../README.md)

Do dziennika wpisuj wyłącznie zanonimizowane wyniki. Nie kopiuj haseł, sesji, tokenów ani surowych nagrań HAR do notatek lub testów.
