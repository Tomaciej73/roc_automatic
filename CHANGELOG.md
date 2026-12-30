# Historia zmian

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
