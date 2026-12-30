# Historia zmian

## 0.2.0 – 2026-12-30

- Dodano dekodowanie danych startowych EU i raport zgodności lokalnego HAR.
- Dodano trzy tryby pracy. Opcjonalny dostawca eu_potwierdzone obsługuje wybrane odbiory i uzupełnianie czynnych kolejek farm w wersji klienta 1.153.0. Nie przeprowadzono testu na serwerze gry.
- Dodano limit logowań, wznowienie po HTTP 401, obsługę Retry-After przy błędach serwera i trwałą pauzę przy konflikcie.
- Migracja SQLite 3 dodaje czas synchronizacji, próby logowania, dane do uzgadniania operacji i historię potwierdzonych zbiorów. Statystyki okresowe są liczone od migracji.
- Dodano rezerwy, wagi, plan pracowników, kontrolę ofert, handel i sojusz. Dostępność w grze opisuje [kontrakt](docs/contract.md).
- Dodano lokalne rekomendacje położenia i obrotu z uwzględnieniem zajętych pól.
- Status init.d odczytuje kondycję poszczególnych kont. Dziennik można równocześnie wysyłać do Docker Logs.
- Zaktualizowano zależności anyio i annotated-types. Zmieniono dystrybucję ustawień na .env.example. Przy aktualizacji zachowaj własny .env, ustaw ROC_VERSION=0.2.0 oraz ROC_CONSOLE=1 lub 0. Stare konta działają domyślnie w obserwacji.
