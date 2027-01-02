# Historia zmian

## 0.16.3 – 2027-01-02

- Odbiór zapłaty za sprzedaż i odbiór ulepszonych koszar są od razu potwierdzane. Wcześniej konto czekało po nich kilka minut.
- Ludzie czekający na resztę obsady wykonują w tym czasie krótsze zlecenie w warsztacie.
- Log podaje stan handlu: żetony, handlarzy, miejsca oraz powód, dla którego bot nie kupuje lub nie sprzedaje.

## 0.16.2 – 2027-01-02

- Farmy i warsztaty pracują, gdy ludzi starcza na nie i na czekające szkolenie lub ulepszenie. Wcześniej stały, dopóki wojsko nie ruszyło.
- Badanie wymagające regionu na mapie kampanii czeka, aż gracz go zdobędzie. Log podaje nazwę regionu.
- Odmowa serwera bez podanej przyczyny nie przerywa pracy konta. To jedno zlecenie wraca po 6 godzinach, reszta toczy się dalej.

## 0.16.1 – 2027-01-02

- Log pokazuje żetony handlowe i eventowe oraz towar `secretary` zamiast `[UKRYTO]`. Hasła, sesje i tokeny logowania są nadal ukryte.

## 0.16.0 – 2027-01-02

- Bot sprzedaje nadwyżki towarów i kupuje braki, których miasto nie wytwarza. Ceny, największa oferta i pojemność portfela żetonów pochodzą z katalogu gry.
- `limity_handlu` przyjmuje też `AUTO`. Pole `kursy_handlu` nie jest już potrzebne, starsze pliki nadal się wczytują.
- Log odróżnia brak do kupienia na rynku od towaru, którego miasto nie produkuje.

## 0.15.0 – 2027-01-02

- Nowa wersja gry nie zatrzymuje już konta. Bot pobiera publiczne pliki klienta, odtwarza format i porównuje wiadomości, których używa. Bez zmian pracuje dalej.
- Przy istotnych zmianach albo nieudanym sprawdzeniu wstrzymuje zlecenia, dalej czyta miasto i podaje w logu, co się zmieniło.
- Tabela możliwości w README odpowiada obecnemu kodowi.

## 0.14.1 – 2027-01-02

- `ROC_VERSION=latest` w .env. Aktualizacja to `git pull` i restart, bez zmiany numeru. Numer wydania jest w komentarzu w .env.example, w pliku VERSION i w logu startu.
- init.d nadal buduje obraz od nowa, gdy kod się zmienił. Numer wpisany w .env działa jak wcześniej.

## 0.14.0 – 2027-01-02

- Każde konto ma własny plik ustawień `konta/<nazwa>.ini` i hasło w `secrets/<nazwa>.json`. Nazwa pliku jest nazwą konta w logach.
- Błąd w pliku jednego konta nie zatrzymuje pozostałych. Log podaje plik i wiersz.
- init.d uruchomiony jako administrator sam nadaje uprawnienia nowym plikom kont i haseł.
- Dotychczasowe ACC.ini i passwords.json działają, dopóki wskazuje je .env. README opisuje przejście.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.14.0.

## 0.13.1 – 2027-01-02

- Kolejka z mniej opłacalnym czasem dobiega końca i rusza od nowa z najlepszym. Wcześniej bot dokładał do niej bez końca ten sam czas.
- Przy braku ludzi obsada przechodzi z najsłabszej farmy na farmę z lepszym plonem na godzinę i osobę, po jednej naraz. Plon uwzględnia premię kultury.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.13.1.

## 0.13.0 – 2027-01-02

- Bot sam rozpoznaje towary brakujące na wojsko, ulepszenia i badania, także na ulepszenia czekające na badanie i na trzy kolejne kroki drzewka. Koszty pochodzą z katalogu gry.
- Ludzie przechodzą do warsztatu z potrzebnym towarem. Bot nie uzupełnia wtedy mniej pilnych kolejek, aż zwolni się obsada.
- Log podaje najbliższe braki z ilością i celem oraz towary, których miasto nie produkuje.
- Nowa wersja gry zatrzymuje konto z komunikatem, że bot wymaga ponownego sprawdzenia i testu. Po aktualizacji bota i restarcie konto rusza samo.
- Zamiast „brak dozwolonego działania zgodnego z ustawieniami” jest „nic do zrobienia w tej chwili”. Bitwy i sojusz mają opis „bot jeszcze tego nie robi”.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.13.0.

## 0.12.1 – 2027-01-02

- Nazwa z `[konto:tomek]` jest od razu kluczem hasła w `secrets/passwords.json` i nazwą w logach. Pola `klucz_hasła` i `alias_logów` zniknęły z przykładu. Starsze pliki z tymi polami nadal działają.
- init.d przebudowuje obraz, gdy kod się zmienił, nawet przy tym samym numerze wersji. Obraz ze starym kodem nie może już dostać numeru nowej wersji.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.12.1.

## 0.12.0 – 2027-01-02

- `punkty_badań` ustala kolejność wydawania punktów badań: badania, cud świata, jedno z nich albo nazwa konkretnej technologii lub cudu. Domyślnie tylko badania, puste pole wstrzymuje wydawanie.
- Wpłata punktów badań we własny cud świata, do liczby skrzyń z katalogu. Skrzynie z prośbą o pomoc bot zostawia sojuszowi.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.12.0.

## 0.11.0 – 2027-01-02

- Badania (`prowadź_badania`): wpłata punktów, a po zebraniu kompletu odblokowanie. Incydenty miasta (`rozwiązuj_incydenty`): sprawdzanie, wysłanie ludzi i odbiór nagrody. Domyślnie wyłączone, bez klejnotów.
- Bez pracy do wykonania miasto jest odczytywane co `przerwa_między_odczytami`, domyślnie losowo co 5–10 minut. Jedno żądanie zapełnia całą wolną kolejkę, na ile pozwala saldo.
- Brak surowców, odmowa pojedynczego zlecenia, nieczytelna odpowiedź i błąd programu nie zatrzymują konta. Odmówione zlecenie wraca po 6 godzinach. Konto staje dopiero po 10 odmowach na dobę, przy blokadzie, złym haśle, nowej wersji gry albo nieoczekiwanym wydatku.
- Długa przerwa serwera nie zatrzymuje konta. Liczbę logowań nadal ogranicza `limit_logowań` na godzinę.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.11.0.

## 0.10.0 – 2027-01-02

- Automatyczny podział pracowników: wojsko, potem ulepszenia, potem produkcja. Gdy brakuje ludzi, bot przestaje uzupełniać tylko tyle kolejek, ile trzeba, zaczynając od kończących się najwcześniej. Nie czeka na zadanie, na które go nie stać.
- `priorytety_produkcji = AUTO` wybiera towar, którego według katalogu najbardziej brakuje na ulepszenia i wojsko.
- Praca warsztatów (`praca_warsztatów`), rozpoczynanie ulepszeń (`rozpoczynaj_ulepszenia`) i odbiór zadań dziennych (`odbieraj_zadania`). Domyślnie wyłączone.
- Towary epoki w kosztach mają nazwy podane przez grę dla danego gracza, bez listy w kodzie.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.10.0.

## 0.9.0 – 2027-01-02

- Domy, warsztaty, koszary, jednostki, ceny i cele ulepszeń stolicy pochodzą z katalogu gry. Awans epoki nie wymaga już zmian w kodzie. Wcześniej bot po cichu pomijał budynki o nowych nazwach, na przykład `Home_Small_2` i minojskich łuczników.
- Szkolenie od zera i uzupełnianie niepełnych oddziałów wszystkich rodzajów wojsk, także w trybie wykonania (`start_pustych_koszar = TAK`).
- `limity_wydatków = AUTO`: koszt z katalogu ograniczają saldo i `rezerwy_zasobów`. Stałe limity nadal działają, puste pole blokuje wydatki. Klejnotów bot nie wydaje.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.9.0.

## 0.8.0 – 2027-01-02

- Odbiór darmowego bonusu dziennego: `odbieraj_bonus_dzienny = TAK` przy włączonym module nagród i trybie wykonania. Domyślnie wyłączony. Bot wysyła żądanie najwyżej raz na dobę bonusu, co najmniej minutę po resecie, i potwierdza je następnym odczytem. Płatnych kroków nie używa.
- Farmy z dekoracją są uruchamiane i uzupełniane tak jak pozostałe. Produkcja samej dekoracji nie jest odbierana.
- Dekoder HAR zgłasza odpowiedzi uszkodzone przez przeglądarkę. Instrukcja nagrywania zaleca Chrome.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.8.0.

## 0.7.0 – 2026-12-31

Protokół gry:

- Odzyskano z klienta 1.153.0 pełny schemat: 93 pliki .proto, 1113 wiadomości, 263 operacje i 69 kodów odmowy. Opis, instrukcja nagrywania HAR i sposób odtworzenia schematu po aktualizacji gry są w docs/protocol.md.
- Dekoder `python -m rocbot.protocol.har` pokazuje nagranie z nazwami pól. Ukrywa tokeny, zapytania w adresach, nicki i nazwy sojuszy, a dane spoza schematu zgłasza na końcu.
- Kod bota używa nazw pól ze schematu zamiast samych numerów.

Praca konta:

- HTTP 401, 417 i odmowa sesji przy zapisie nie zatrzymują już konta na stałe. Bot loguje się ponownie po `wznowienie_sesji_po`, a odrzucone zlecenie może zaplanować od nowa, najwyżej dwa razy z rzędu.
- Utrata odpowiedzi albo odpowiedź niezgodna ze zleceniem wstrzymuje zmiany tylko do pierwszego pełnego odczytu rozpoczętego co najmniej 5 minut po wysłaniu. Zlecenie jest wtedy rozliczane według stanu miasta i nie jest wysyłane drugi raz w tym samym stanie. Zapis, przy którym nie udało się nawiązać połączenia, nie został wysłany, więc niczego nie wstrzymuje.
- Jeśli odpowiedź pokazuje wydatek większy niż koszt zlecenia, konto zatrzymuje się z osobnym powodem. Log podaje zasób i różnicę.
- HTTP 408, chwilowe odmowy odczytu i brak wolnego miejsca w kolejce nie zatrzymują konta. Powód odmowy trafia do logu z nazwą ze schematu. Odmowa jest rozpoznawana po `errorType`, także przy HTTP 200.

Odczyt miasta:

- Obsada pochodzi z najnowszej listy w odpowiedzi. Wcześniej bot mógł widzieć 3 wolnych pracowników zamiast 8.
- Pominięte saldo oznacza zero. Dodatkowa produkcja dekoracji nie liczy się do kolejki budynku.
- O gotowości produkcji decyduje serwer. Prognoza końca uwzględnia krótszy czas niepełnego oddziału.
- Termin bonusu dziennego wynika z godziny resetu, a nie z 24 h od ostatniego odbioru.
- Odbierana jest też sprzedaż widoczna tylko dla sojuszu. Budynek w budowie nie dostaje zleceń.

Raport HAR podaje wynik i straty bitwy, właściwą nagrodę incydentu oraz odmowy serwera. Przy kilku odczytach miasta w nagraniu pokazuje ostatni, zamiast je sumować. Wyciąg z katalogu pokazuje ceny.

## 0.6.1 – 2026-12-31

- Poprawiono sprawdzanie odpowiedzi przy odbiorze wojska. Uzgadnianie według stanu koszar obsługuje również przerwany odbiór z 0.6.0. Nie powtarza wysłanej operacji i nie dolicza jednostek przy braku dowodu.
- Dodano liczniki typów odpowiedzi bez surowych danych. Nierozliczony odbiór wojska blokuje zmiany i pozwala dalej pobierać stan.
- Zamiast identycznego komunikatu o rezerwie dla każdej receptury dziennik podaje liczbę pominiętych wariantów i farm o tej samej wymaganej obsadzie.

## 0.6.0 – 2026-12-31

- Odzyskiwanie sesji po rozpoznanym konflikcie, przywracanie starszych pauz w SQLite i oczekiwanie na dostępny termin logowania. Brak ponowienia wysłanych zapisów.
- Warianty produkcji farm wprost z katalogu poziomu, ranking według czasu, wydajności i obsady. W diagnostyce widoczne plony, premia i zapotrzebowanie na pracowników.
- Osobne liczenie obsady cudu świata i handlarzy, prognoza terminu nagrody dziennej, opcjonalny odbiór produkcji Stonehenge, odbiór bransolet i ulepszenia farmy.
- Stan oddziałów w koszarach, obsługa odbioru uzupełnień i osobne zezwolenie na szkolenie pełnych oddziałów. Koszty wymagają danych z katalogu i limitów w ACC.ini. Uzupełnienia częściowe oraz łucznicy pozostają w symulacji.
- Raport HAR łączy obie oferty ze sprzedażą i odróżnia liczebność oddziału od przyrostu po szkoleniu.

## 0.5.0 – 2026-12-30

- Trzy niezależne, domyślnie wyłączone odbiory obejmują zapłatę za sprzedaż, wyszkoloną piechotę i kawalerię oraz ukończone ulepszenie koszar piechoty. Po odpowiedzi wymagane jest osobne potwierdzenie stanu. Testowano lokalnie na danych HAR i syntetycznych.
- Diagnostyka pokazuje miejsca handlowe, kolejki i obsadę koszar, zakończenie ulepszenia i pracowników przy incydentach. Powtarzające się oddziały tego samego typu są sumowane.
- Analiza HAR obsługuje anulowania, zbiorcze szkolenia, odbiór wojska bez nazwy zasobu, handel, etapy bitwy i incydenty. Polecenie `python -m rocbot.catalog` wydobywa wybrane dane katalogu z logów DEBUG.
- Przy ręcznej obsłudze Compose ustaw ROC_VERSION=0.5.0. Samo ALL nie włącza nowych odbiorów.

## 0.4.1 – 2026-12-30

- Każde logowanie odświeża dane konta i katalog budynków niezależnie od modułów. Na obsługiwanej wersji odświeżane są też miejsca handlowe. Każdy cykl pobiera aktualny stan, również po częściowym odczycie miasta.
- Czas produkcji, obsada, poziom i pojemność kolejki wynikają z bieżącego miasta. Start pustej farmy domowej wymaga zgodnego przykładu z tego samego odczytu. Ręczne plony w ACC.ini służą tylko do diagnostyki.
- DEBUG pokazuje zmiany liczby pracowników, poziomów, pojemności kolejek i sald. Dla ręcznej obsługi Compose ustaw ROC_VERSION=0.4.1.

## 0.4.0 – 2026-12-30

- init.d przed wymianą kontenera buduje brakujący obraz z lokalnego Dockerfile i sprawdza konfigurację. Używa wersji z VERSION oraz wyświetla błędy Compose.
- ACC.ini obsługuje przełączniki TAK/NIE, listy modułów i ALL. Błędy wskazują wiersz, sekcję oraz ustawienie. Dodano walidator bez logowania do gry.
- Dodano uruchamianie pustej farmy domowej poziomu 6 na 120 minut i dołożenie drugiego zlecenia. Rozpoczynanie pustych kolejek jest domyślnie wyłączone. Sprawdzono offline na HAR i danych syntetycznych.
- Diagnostyka pokazuje salda, czasy, powody pominięcia pustych farm, orientacyjne plony z ustawień, indeks bonusu i liczbę incydentów miasta. Rozwiązanie incydentu i odbiór bonusu dziennego pozostają wyłączone.
- Przy ręcznym użyciu Compose ustaw ROC_VERSION=0.4.0 w prywatnym .env. Przed uruchomieniem sprawdź tryb, ponieważ dotychczas błędna lista ALL może teraz uruchomić konto.

## 0.3.1 – 2026-12-30

- Bot odnajduje profil po loginie, świecie i mieście. Zmiana nagłówka sekcji, aliasu lub klucza hasła zachowuje historię. Migracja SQLite 4 indeksuje stare klucze bez przepisywania powiązanych tabel. Przy kilku historiach wstrzymuje się tylko dane konto.
- Konsola pokazuje godzinę, poziom, konto ze światem EU, moduł i krótki komunikat po polsku. Zdarzenie odtworzenia profilu oraz liczby wolnych i zajętych są widoczne przy włączonej diagnostyce. To samo podsumowanie jest w polu message w JSONL.
- Przed aktualizacją zatrzymaj usługę, wykonaj kopię katalogu danych i ustaw ROC_VERSION=0.3.1 w lokalnym .env.

## 0.3.0 – 2026-12-30

- Krótkie kolorowe logi Dockera, opcjonalny widok bez INFO i format JSON. Plik roc.jsonl zawiera zdarzenia strukturalne. Dotychczasowy roc.log pozostał tekstowy. Oba są rotowane i kompresowane.
- Dodano alias_logów do ACC.ini. Zmiana nazwy wyświetlanej zachowuje klucz hasła, terminy i historię SQLite.
- Diagnostyka pokazuje parametry synchronizacji, odpowiedzi HTTP i protobuf, stan pracowników oraz kolejki poszczególnych farm.
- Rozdzielono dodatkowe wpisy pojawiające się przy handlu od pracowników miasta. Nieznany typ lub przydział ma teraz osobny powód diagnostyczny.
- Przy aktualizacji ustaw ROC_VERSION=0.3.0. Dotychczasowe ROC_CONSOLE=1 włącza kolory.

## 0.2.1 – 2026-12-30

- Docker Compose buduje obraz RoCBot z lokalnego Dockerfile przy `docker compose up -d`. Pomija próbę pobrania gotowego obrazu aplikacji z rejestru.

## 0.2.0 – 2026-12-30

- Dodano dekodowanie danych startowych EU i raport zgodności lokalnego HAR.
- Dodano trzy tryby pracy. Opcjonalny dostawca eu_potwierdzone obsługuje wybrane odbiory i uzupełnianie czynnych kolejek farm w wersji klienta 1.153.0. Nie przeprowadzono testu na serwerze gry.
- Dodano limit logowań, wznowienie po HTTP 401, obsługę Retry-After przy błędach serwera i trwałą pauzę przy konflikcie.
- Migracja SQLite 3 dodaje czas synchronizacji, próby logowania, dane do uzgadniania operacji i historię potwierdzonych zbiorów. Statystyki okresowe są liczone od migracji.
- Dodano rezerwy, wagi, plan pracowników, kontrolę ofert, handel i sojusz. Dostępność w grze opisuje [kontrakt](docs/contract.md).
- Dodano lokalne rekomendacje położenia i obrotu z uwzględnieniem zajętych pól.
- Status init.d odczytuje kondycję poszczególnych kont. Dziennik można równocześnie wysyłać do Docker Logs.
- Zaktualizowano zależności anyio i annotated-types. Zmieniono dystrybucję ustawień na .env.example. Przy aktualizacji zachowaj własny .env, ustaw ROC_VERSION=0.2.0 oraz ROC_CONSOLE=1 lub 0. Stare konta działają domyślnie w obserwacji.
