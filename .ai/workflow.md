# Praca nad RoCBot 0.2.0

## Źródła i granice

Repozytorium bazowe roc_automatic 0.1.0-pre.2, projekt referencyjny mfbot 7334ef5c, lokalny roc_stan.py, HAR klienta 1.153.0. Pliki prywatne pozostają poza Git i kontekstem Dockera. Do diagnostyki używać wyłącznie lokalnych agregatów. Nie odtwarzać sesji z nagrań. Zmiany wersji klienta wymagają ponownego potwierdzenia formatów.

## Wnioski z MFBot/Common

| Plik | Przeniesienie wzorca |
|---|---|
| Bot.cs | Walidacja sekcji i odrębny cykl życia każdego konta w app.serve |
| Account.cs | AcquireAccountLock, Send, Pause, executeBotLoopIteration i oszczędności odpowiadają Runner, blokadzie, polityce rezerw i trwałej pauzie |
| Server.cs | Osobny klient HTTP i sesja, walidacja świata, ograniczenie liczby logowań, rozdzielenie utraty sesji od odmowy i błędu sieci |
| Response.cs | DecodeRawResponse i ApplyResponseData rozdzielone na kontrolę wire, typowane DTO i weryfikację skutku |
| ThreadManager.cs | Anulowanie przez asyncio, zamknięcie przez AsyncExitStack, jeden termin APScheduler na konto |
| FortressTasker.Resources.cs | Gotowość odbioru z kolejki i sprawdzanie zmiany salda |
| FortressTasker.Buildings.cs | Najpierw wymagania i oszczędności, potem wybór według kolejności |
| FortressTasker.Units.cs | CanTrain obejmuje miejsce, koszty, szkolonych i stan bieżący |
| ArenaTasker.cs | Filtry przed wyborem walki i uwzględnienie oczekiwania |
| GuildTasker.cs | Osobny moduł i terminy sojuszu |
| RewardTasker.cs | Odrzucenie wygasłych ofert, deduplikacja oraz ponowna synchronizacja po odbiorze |

## Procedura po zmianie klienta

1. Sprawdzić stan Git, wersję, rozmiar i kompletność lokalnego HAR. Przeczytać wyłącznie potrzebne odpowiedzi i typy operacji. Porównać liczbę DTO, typy wire, relacje i stan przed oraz po.
2. Odtworzyć format w syntetycznych testach, porównać bajty żądań offline. Przetestować także obcy budynek, płatną zmianę, utratę odpowiedzi, powtórzenie i restart.
3. Dopuścić konkretną wersję i operację tylko po wykazaniu zgodności. Uaktualnić docs/contract.md i rejestr braków. Symulacja nie zapisuje zamiaru ani zysku.
4. Sprawdzić Ruff, Pytest, Compose, cykl init.d na wyłączonych kontach. Podnieść VERSION i ROC_VERSION w przykładzie oraz lokalnym .env. Opisać zmiany i zaproponować commit. Bez automatycznej publikacji.

## Weryfikacja 0.2.0

- Wersja środowiska uruchomieniowego Python 3.15.3 w kontenerze. Ruff i formatowanie 28 plików. W obrazie verify przeszły 142 testy Pytest. Pip check nie zgłosił konfliktów.
- Test scripts/release.sh 0.2.0 na Docker Desktop z Bash przez WSL. Użyto lokalnej przejściówki do docker.exe w ignorowanej .venv, ponieważ dystrybucja Ubuntu nie miała aktywnej integracji z gniazdem Dockera. Osobny projekt testowy uruchomił wyłącznie wyłączone konta. Start, status, logs, restart, awaria konfiguracji, trwałość bazy i zachowanie po ręcznym stop przeszły. Nie instalowano usługi na VPS.
- Raport rocbot.har na dostarczonym zapisie pokazał 40 budynków, 34 wpisy produkcji, 25 jawnych sald i 45 technologii. W pierwszym odczycie 4 z 17 pracowników było wolnych. Po zleceniu u rzemieślnika w WorkersPush wolny był 1. Stan przydziałów z opisu sprawdza osobny test syntetyczny.
- Odtworzono dodatkowo cykle Runner z bazą w pamięci, HTTPX MockTransport, sztucznym logowaniem i zegarem nagrania. Po kolejnych odbiorach trzech grup nie pozostały nierozliczone operacje. Z czterech kwalifikujących się farm użytkownik uzupełnił trzy. Przy pełnej liście algorytm wybrał też farmę bez zarejestrowanej odpowiedzi. Porównanie całej sekwencji ograniczono więc do trzech nagranych farm i ich pracowników. Dla każdej z nich potwierdzono ofertę, żądanie oraz rozliczenie. Kolejność doboru może różnić się od kliknięć gracza.
- Kolejne odczyty w teście składały się z pierwszego startup i zmian z odpowiedzi. To test offline. Nie dowodzi, że kolejny startup w tej samej sesji na serwerze zwróci pełny stan. Zmiana wersji automatycznie blokuje dostawcę zapisów.
