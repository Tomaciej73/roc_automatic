# Co potwierdza kod plannera

Źródłem jest [bbqhax42/roc-city-planner, rewizja ad54bb7](https://github.com/bbqhax42/roc-city-planner/tree/ad54bb734c197a20852dd631eb661e98e1dab36c). Analiza dotyczy kodu i opisu autora. Nie otrzymaliśmy oficjalnej specyfikacji wydawcy ani nagrania sesji produkcyjnej. Testy RoCBot używają wyłącznie danych syntetycznych. Odwołania do pól poniżej opisują tę rewizję. Zmiana wersji klienta może przerwać odczyt.

## Logowanie i sesja

[client.py](https://github.com/bbqhax42/roc-city-planner/blob/ad54bb734c197a20852dd631eb661e98e1dab36c/client.py) obsługuje cookie jednokrotnego użycia przez `/api/play` z atomową wymianą pliku oraz wariant z hasłem. [planner.py](https://github.com/bbqhax42/roc-city-planner/blob/ad54bb734c197a20852dd631eb661e98e1dab36c/planner.py) wybiera w `TypedLogin` hasło i nie utrwala cookies. Drugi wariant jest podstawą klienta EU w RoCBot.

1. GET strony startowej portalu EU ustanawia cookies sesji HTTP. POST JSON do `/api/login` zwraca `redirectUrl`. Każde konto ma osobny AsyncClient i własny magazyn cookies w RAM.
2. Przejście do strony eu0 ustanawia sesję przeglądarkową. Wersja klienta pochodzi z treści strony. RoCBot ogranicza przekierowania do HTTPS na eu0, sprawdza każdy krok i nie przekazuje hasła do adresu zwróconego przez serwer.
3. POST do `/core/api/account/play` korzysta z `BROWSER_SESSION`, metadanych z klienta referencyjnego i pustego wyboru świata. Dopiero odpowiedź rozstrzyga o `worldId`. Wymagana jest zgodność z polem `świat` w ACC.ini, obecność `sessionId` i sprawdzony adres HTTPS w domenie gry. Nazwa użytkownika jest potrzebna tylko do uwierzytelnienia i rozróżnienia stanu w bazie.
4. Dalsze odczyty to POST protobuf na serwer wskazany w odpowiedzi. Klient ustawia identyfikator sesji, wersję klienta i nowe UUID każdego żądania. `ReadOnly` dopuszcza tylko `startup`, `gamedesign` i `city`. Po pierwszym pobraniu wersji i definicji kolejne synchronizacje tej sesji odczytują samo miasto.
5. Dla odczytów HTTP 401 oraz 202 z kodem 555876709 w polu 5 oznaczają utratę sesji według klienta. Inne 202 oznaczają odmowę. Żadna z tych odpowiedzi nie potwierdza sukcesu. Po utracie sesji RoCBot nie próbuje odzyskiwać jej w pętli.

## Dane binarne i modele

[pb.py](https://github.com/bbqhax42/roc-city-planner/blob/ad54bb734c197a20852dd631eb661e98e1dab36c/pb.py) jest ręcznym czytnikiem protobuf bez plików .proto. Implementacja w `src/rocbot/providers/wire.py` obsługuje varint, fixed64, pola długościowe i fixed32. Sprawdza zakres tagów, długości, liczność pól i długość varint. Nie interpretuje dowolnych bajtów jako tekstu. Odpowiedź zawiera powtarzane Any w polu 1. W Any pola 1 i 2 to odpowiednio typ i dane. Dla odczytu miasta wymagany jest dokładnie jeden CityDTO. Sam poprawny protobuf nie potwierdza wykonania operacji.

| Odczyt | Zapytanie według źródła | Co wykorzystuje usługa |
| --- | --- | --- |
| startup | Puste ciało | Poprawność koperty Any. Zawartość nie jest źródłem salda |
| gamedesign | Pole 1 o wartości `invalid`, zgodnie z funkcją game_data | Pierwszy element odpowiedzi, jego powtarzane pole 2 i BuildingDefinitionDTO. Tylko przy włączonej optymalizacji miasta |
| city | Pole 2 z Timestamp w rozdzielczości 100 ns i pole 3 z identyfikatorem miasta | Tożsamość miasta w polu 3 lub 2, budynki w 4 |

[cityplan.py](https://github.com/bbqhax42/roc-city-planner/blob/ad54bb734c197a20852dd631eb661e98e1dab36c/cityplan.py) łączy obiekty budynków z definicjami. W BuildingDTO identyfikator pochodzi ze ścieżki 1/1/1, nazwa z 2, położenie z 4 i 5, obrót z 9, skórka z 15, poziom z 18. Otrzymana kultura jest sumą zmian ze znakiem z 21/2. W BuildingDefinitionDTO nazwa jest w 1, typ w 2, wymiary w 3 i 4, komponenty w 5, rodzaj w 10, a progi premii w 11/1. Zero dla pominiętych pól liczbowych stosujemy wyłącznie tam, gdzie tak czyta je planner.

Planner analizuje też zasięg i emisję kultury, modyfikatory epoki i poziomu, powierzchnie pól, skórki i wyjątki budowli specjalnych. Dopasowuje ratusz i szuka rozkładu metodą symulowanego wyżarzania. RoCBot stosuje prostszą heurystykę oszczędzającą pamięć. Grupuje odbiorców o takich samych wymiarach, odrzuca rozpoznane emitery, ratusz, stałe nawadnianie, dziedzictwo i skórki. Sprawdza, czy zamiana dwóch miejsc przy zachowaniu zaobserwowanej kultury zwiększyłaby liczbę budynków na najwyższym progu. To wskazówka w logu. Nie uwzględnia wszystkich efektów specjalnych, nie sprawdza możliwości ruchu i niczego nie przesuwa. Nie wykonujemy pobranych wyrażeń i nie wczytujemy pickle. Pobieranie dużych definicji jest serializowane między kontami, a przetwarzanie przeniesione poza pętlę asyncio.

[requirements.txt](https://github.com/bbqhax42/roc-city-planner/blob/ad54bb734c197a20852dd631eb661e98e1dab36c/requirements.txt) wymienia requests, brotli i zstandard. RoCBot używa HTTPX z obsługą obu kompresji. Własne zależności produkcyjne i testowe są przypięte osobno.

## Granice integracji

Wzmianki w komentarzach o długości produkcji farm, bitwach lub innych wywołaniach nie definiują kontraktu zmiany stanu. W badanych plikach brakuje wystarczającego opisu magazynu, wolnych pracowników, czasów bieżących produkcji, kosztów i dowodów wykonania działań. Brak danych pozostaje wartością nieznaną. Modele Offer, Receipt i dodatkowe pola Snapshot w RoCBot definiują wyłącznie wewnętrzną granicę między harmonogramem i dostawcą. Identyfikatory z testów nie są identyfikatorami API gry.

Aby dodać realną operację, trzeba zweryfikować uprawnienia do niej, definicje żądań i odpowiedzi dla konkretnej wersji, znaczenie kosztów i walut premium, niezależny odczyt potwierdzenia oraz zasady deduplikacji. Dostawca EU nie oferuje żadnej operacji zapisu. Oryginalne repozytorium pozostało bez zmian.
