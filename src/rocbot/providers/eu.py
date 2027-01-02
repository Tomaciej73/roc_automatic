"""Klient regionu EU z osobnym dostawcą operacji zweryfikowanych."""

import asyncio
import re
import time
import uuid
from dataclasses import replace
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from rocbot.logging import event, mask
from rocbot.policies import refusal
from rocbot.protocol.check import client_files
from rocbot.protocol.names import (
    CityDTO,
    GameDesignRequest,
    GetSlotsRequest,
    SoftErrorType,
    WrappedResponse,
)
from rocbot.providers import Pending, collections, compat, market, production, wire
from rocbot.validation import Declined, Pause, ProtocolError, SessionExpired, Temporary, Unexplained

PORTAL = "https://eu-play.riseofcultures.com"
GAME = "https://eu0.riseofcultures.com"
_DESIGN_LOCK = asyncio.Lock()
OPERATIONS = {
    "collect": ("ResourceCollector", production.PATHS["collect"]),
    "produce": ("ProductionManager", production.PATHS["produce"]),
    "train": ("ArmyManager", production.PATHS["produce"]),
    **collections.OPERATIONS,
}
# Bez katalogu i listy ofert konto pracuje dalej, dlatego odmowa tych odczytów go nie zatrzymuje.
OPTIONAL = frozenset({"gamedesign", "trading/slots", "trading/global-offers"})
READS = OPTIONAL | {"startup", "city"}
CALLS = READS | OPERATIONS.keys()
# Metadane z client.py. Dodatkowa weryfikacja przerywa logowanie.
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"
)


def checked_url(value, page=False):
    if (
        not isinstance(value, str)
        or not value.isascii()
        or "\\" in value
        or any(c.isspace() for c in value)
    ):
        raise ProtocolError("invalid_url")
    parts = urlsplit(value)
    host = parts.hostname or ""
    if (
        parts.scheme != "https"
        or parts.netloc != host
        or parts.fragment
        or not host.endswith(".riseofcultures.com")
        or not re.fullmatch(r"[a-z0-9.-]+", host)
        or (page and host != urlsplit(GAME).hostname)
        or (not page and parts.query)
    ):
        raise ProtocolError("untrusted_destination")
    return value


def obj(response):
    data = response.json()
    if not isinstance(data, dict):
        raise ProtocolError("expected_object")
    return data


def declined(raw):
    try:
        return wire.Fields(raw).number(WrappedResponse.ERROR_TYPE) != SoftErrorType.NONE
    except ProtocolError:
        return False


class ReadOnly:
    capabilities = frozenset()

    def __init__(self, account, password, transport=None):
        self.account = account
        self.password = password
        mask(password.get_secret_value())
        self.http = httpx.AsyncClient(
            timeout=account.timeout,
            follow_redirects=False,
            transport=transport,
            headers={"User-Agent": UA},
            trust_env=False,
        )
        self.session = None
        self.version = None
        self.files = None
        # Lista zmian w formacie nowej wersji gry. None oznacza brak wyniku.
        self.changes = None
        self.told = None
        self.ready = False
        self.design = None
        self.current = None
        self.people = None
        self.book = None
        self.previous = 0
        self.last_full = 0
        mask(account.username)
        for code in account.bonus_codes:
            mask(code)

    async def _request(self, label, method, url, *, limit=4 << 20, **kwargs):
        delay = self.account.min_interval - (time.monotonic() - self.previous)
        if delay > 0:
            event(self.account, "http", label, "rate_limit", level="DEBUG", wait_s=round(delay, 1))
            await asyncio.sleep(delay)
        start = time.monotonic()
        try:
            async with self.http.stream(method, url, **kwargs) as r:
                for cookie in r.cookies.jar:
                    mask(cookie.value)
                status = r.status_code
                event(
                    self.account,
                    "http",
                    label,
                    "response",
                    level="DEBUG",
                    method=method,
                    status=status,
                    elapsed=time.monotonic() - start,
                )
                if r.headers.get("cf-mitigated") == "challenge":
                    raise Pause("challenge")
                if status == 403:
                    raise Pause("blocked")
                if status == 429 or (status >= 500 and "retry-after" in r.headers):
                    retry = r.headers.get("retry-after", "")
                    if retry.isdigit() and len(retry) < 9:
                        raise Temporary(int(retry), refused=status == 429)
                    try:
                        delay = parsedate_to_datetime(retry).timestamp() - time.time()
                    except ValueError, OverflowError, TypeError:
                        delay = 0
                    raise Temporary(max(0, delay), refused=status == 429) from None
                if status == 408 or status >= 500:
                    raise Temporary()
                # Klient gry po 417 pokazuje to samo okno co po odmowie REQUEST_SESSION_EXPIRED.
                if status in (401, 417) and label in CALLS:
                    raise SessionExpired("session_expired")
                if status in (301, 302, 303, 307, 308) and label == "page":
                    return httpx.Response(status, headers=r.headers)
                if status in (400, 404, 409, 422) and label in OPERATIONS:
                    # Błąd żądania: serwer go nie wykonał. Reszta pracy konta toczy się dalej.
                    raise Declined(f"{label}_http_{status}")
                if status != 200 and not (status == 202 and label in CALLS):
                    raise Pause(f"{label}_http_{status}")
                data = bytearray()
                async for chunk in r.aiter_bytes(chunk_size=65536):
                    if len(data) + len(chunk) > limit:
                        raise ProtocolError("size_limit")
                    data.extend(chunk)
                if re.search(rb"(?:captcha|cf-chl-|challenge-platform)", data[:4096], re.I) and (
                    label not in READS or data.lstrip().startswith(b"<")
                ):
                    raise Pause("challenge")
                # Klient rozpoznaje odmowę po samym errorType, bez względu na status.
                if status == 202 or label in CALLS and declined(data):
                    self._refused(label, data)
                    status = 202
                return httpx.Response(status, content=bytes(data))
        except httpx.TransportError as exc:
            event(
                self.account,
                "http",
                label,
                "transport_error",
                level="DEBUG",
                reason=type(exc).__name__,
            )
            if label in READS and isinstance(exc, httpx.TimeoutException):
                raise
            # Bez połączenia żądanie nie wyszło, więc zapis na pewno nie został wykonany.
            unsent = isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout))
            raise Temporary(refused=unsent) from exc
        finally:
            self.previous = time.monotonic()

    def _refused(self, label, raw):
        """Odmowa gry. Bez wyjątku wraca tylko zlecenie oparte na starym stanie."""
        code = wire.Fields(raw).number(WrappedResponse.ERROR_TYPE)
        # Do dziennika trafia nazwa ze schematu. Tekstów z serwera nie zapisujemy.
        name = SoftErrorType(code).name if code in SoftErrorType else code
        reason = f"declined_{name}"
        event(self.account, "http", label, "declined", level="WARNING", reason=reason)
        if code == SoftErrorType.REQUEST_SESSION_EXPIRED:
            raise SessionExpired("session_taken")
        if code == SoftErrorType.REQUEST_CLIENT_OUT_OF_DATE:
            raise SessionExpired("new_version")
        busy = code == SoftErrorType.REQUEST_CONCURRENCY_TIMEOUT
        if label in READS:
            # Pominięty kod to NONE. Podobnie jak błąd nieokreślony nie mówi, że odczyt jest zabroniony.
            passing = busy or code in (SoftErrorType.NONE, SoftErrorType.GENERAL_UNKNOWN)
            if passing and label not in OPTIONAL:
                raise Temporary()
            raise Pause("read_declined")
        if busy:
            raise Temporary(refused=True)
        if code == SoftErrorType.GENERAL_UNKNOWN:
            raise Unexplained()
        if not code:
            # Nie wiadomo, czy zapis wszedł. Rozstrzygnie to późniejszy odczyt.
            raise Temporary()
        if code != SoftErrorType.PRODUCTION_NO_FREE_PRODUCTION_SLOT:
            raise Declined(reason)

    async def _login(self):
        await self._request("landing", "GET", PORTAL + "/")
        result = obj(
            await self._request(
                "login",
                "POST",
                PORTAL + "/api/login",
                headers={"origin": PORTAL, "referer": PORTAL + "/"},
                json={
                    "username": self.account.username,
                    "password": self.password.get_secret_value(),
                    "useRememberMe": True,
                },
            )
        )
        url = checked_url(result.get("redirectUrl"), True)
        for _ in range(6):
            for token in parse_qs(urlsplit(url).query).get("token", []):
                mask(token)
            page = await self._request("page", "GET", url, headers={"referer": PORTAL + "/"})
            if page.status_code == 200:
                break
            if not page.headers.get("location"):
                raise ProtocolError("missing_location")
            url = checked_url(urljoin(url, page.headers["location"]), True)
        else:
            raise ProtocolError("redirect_limit")
        match = re.search(r"""clientVersion\s*[=:]\s*["'](\d+(?:\.\d+)*)["']""", page.text)
        if not match:
            raise ProtocolError("client_version")
        self.version = match[1]
        self.files = client_files(page.text)
        meta = dict(
            clientVersion=self.version,
            deviceHardware="Browser",
            deviceName="Browser",
            locale="en_DK",
            networkType="wlan",
            operatingSystemName="browser",
            operatingSystemVersion="154.0.0.0",
            platform="Browser",
            userAgent=UA,
            deviceManufacturer="Apple",
            device="Apple Browser",
            appStore="None",
            plariumMetadata=None,
        )
        body = dict(
            network="BROWSER_SESSION", token="", worldId=None, createDeviceToken=False, meta=meta
        )
        a = obj(
            await self._request(
                "account",
                "POST",
                GAME + "/core/api/account/play",
                json=body,
                headers={"authorization": "Basic", "origin": GAME, "referer": GAME + "/"},
            )
        )
        if (
            not isinstance(a.get("worldId"), (str, int))
            or isinstance(a["worldId"], bool)
            or str(a["worldId"]) != self.account.world
        ):
            raise Pause("world_mismatch")
        self.server = checked_url(a.get("url")).rstrip("/")
        token = a.get("sessionId")
        if (
            not isinstance(token, str)
            or not token.isascii()
            or not token.isprintable()
            or not token.strip()
        ):
            raise ProtocolError("invalid_session")
        mask(token)
        self.session = token

    @property
    def compatible(self):
        """Wersja sprawdzona przy wydaniu bota albo nowsza bez zmian w używanym formacie."""
        return self.version == production.VERSION or self.changes == []

    async def _check_version(self):
        """Nową wersję porównaj z używanym formatem. Wynik trafia do dziennika raz na logowanie."""
        if self.version == production.VERSION:
            return

        def started():
            event(self.account, "accounts", "game_version", "version_check", client_version=seen)

        seen = self.version
        self.changes = await compat.changes(seen, self.files, started)
        result = (
            "version_unknown"
            if self.changes is None
            else "version_changed"
            if self.changes
            else "version_compatible"
        )
        if self.told != (self.session, result):
            self.told = (self.session, result)
            event(
                self.account,
                "accounts",
                "game_version",
                result,
                level="INFO" if self.compatible else "ERROR",
                client_version=seen,
                supported=production.VERSION,
                changes=(self.changes or [])[:12],
                count=len(self.changes or []),
            )
        elif not self.compatible:
            event(self.account, "accounts", "game_version", "orders_held", client_version=seen)

    async def _read(self, operation, item=None):
        if operation not in READS or not self.session:
            raise Pause("NOT_SUPPORTED")
        headers = self._headers()
        return await self._read_with_retry(operation, headers, item)

    def _headers(self):
        return {
            "accept": "application/x-protobuf",
            "content-type": "application/x-protobuf",
            "authorization": "Basic",
            "origin": GAME,
            "referer": GAME + "/",
            "x-appstore": "None",
            "x-clientversion": self.version,
            "x-auth-token": self.session,
            "x-os": "Browser",
            "x-platform": "Browser",
        }

    async def _read_with_retry(self, operation, headers, item):
        async for attempt in AsyncRetrying(
            retry=retry_if_exception_type(httpx.TimeoutException),
            stop=stop_after_attempt(2),
            wait=wait_exponential(min=2),
            reraise=True,
        ):
            with attempt:
                if attempt.retry_state.attempt_number > 1:
                    event(
                        self.account,
                        "http",
                        operation,
                        "retry_timeout",
                        level="DEBUG",
                        attempt=attempt.retry_state.attempt_number,
                    )
                body = {
                    "startup": b"",
                    "trading/slots": wire.field(GetSlotsRequest.GET_AT, production.stamp()),
                    "city": wire.city_request(self.account.city),
                    "gamedesign": wire.field(GameDesignRequest.CHECKSUM, b"invalid"),
                    "trading/global-offers": market.search(item or "", production.stamp()),
                }[operation]
                headers["x-request-id"] = str(uuid.uuid4())
                response = await self._request(
                    operation,
                    "POST",
                    self.server + "/game/" + operation,
                    headers=headers,
                    content=body,
                    limit=(48 if operation == "gamedesign" else 12) << 20,
                )
        return response.content

    @property
    def needs_login(self):
        return self.session is None

    def _reset(self):
        self.session = None
        self.ready = False
        self.design = None
        self.current = None
        self.people = None
        self.last_full = 0
        self.book = None
        self.http.cookies.clear()

    def parse(self, data):
        return wire.startup(data, self.account.city, self.design)

    async def _catalog(self):
        # Katalog zależy od sesji i wersji. Po zmianie poziomu dane budynku
        # pochodzą z bieżącego CityDTO, dobieramy definicję po aktualnej nazwie.
        self.design = None
        async with _DESIGN_LOCK:
            try:
                raw = await self._read("gamedesign")
            except Pause as exc:
                if str(exc) != "read_declined":
                    raise
                raw = b""
            try:
                self.design = await asyncio.to_thread(wire.definitions, raw)
            except ProtocolError, ValueError:
                event(
                    self.account,
                    "validation",
                    "gamedesign",
                    "skipped",
                    level="WARNING",
                    reason="missing_building_definitions",
                )
            else:
                catalog = None
                if self.account.debug:
                    from rocbot.catalog import sample

                    try:
                        catalog = await asyncio.to_thread(sample, raw)
                    except ProtocolError, ValueError:
                        pass
                event(
                    self.account,
                    "validation",
                    "gamedesign",
                    "BuildingDefinitionDTO",
                    catalog=catalog,
                    level="DEBUG",
                    response_bytes=len(raw),
                    count=len(self.design),
                )

    async def _trade_slots(self):
        try:
            raw = await self._read("trading/slots")
        except Pause as exc:
            if str(exc) != "read_declined":
                raise
        else:
            try:
                slots = wire.trade_slots(raw)
            except ProtocolError:
                pass
            else:
                event(
                    self.account,
                    "validation",
                    "trading/slots",
                    "validated",
                    level="DEBUG",
                    count=slots,
                )
                try:
                    self.book = collections.slots(raw)
                except ProtocolError, UnicodeDecodeError:
                    # Sama liczba miejsc nie jest dowodem zakończonej sprzedaży.
                    self.book = None
                return slots
        event(
            self.account,
            "validation",
            "trading/slots",
            "skipped",
            level="WARNING",
            reason="trade_slots_unknown",
        )
        return None

    async def _market(self, data, state):
        """Handlarze, ceny i oferty brakujących towarów. Kłopot z rynkiem nie zatrzymuje reszty."""
        if not self.book or not getattr(self.design, "rates", None):
            return
        try:
            book = market.prepare(self.book, data, self.account.city, self.design)
            self.book = book
            for item in market.wanted(state, self.account, book):
                raw = await self._read("trading/global-offers", item)
                found = market.listings(raw, item)
                event(
                    self.account,
                    "TradeManager",
                    "market",
                    "validated",
                    level="DEBUG",
                    target=item,
                    count=len(found),
                )
                self.book = replace(self.book, listings=self.book.listings | found)
            details = market.report(state, self.account, self.book)
            event(self.account, "TradeManager", "market", "analyzed", **details)
        except (Pause, ProtocolError, ValueError) as exc:
            if isinstance(exc, Pause) and str(exc) != "read_declined":
                raise
            event(
                self.account, "TradeManager", "market", "skipped", level="WARNING", reason="market"
            )

    async def sync(self):
        # Nie pozostawiaj aktywnych ofert ani obsady po nieudanym odczycie.
        self.current = None
        self.people = None
        self.last_full = 0
        self.book = None
        try:
            if self.session is None:
                self._reset()
                event(self.account, "accounts", "login", "started")
                started = time.monotonic()
                try:
                    await self._login()
                except Exception as exc:
                    event(
                        self.account,
                        "accounts",
                        "login",
                        "failed",
                        level="ERROR",
                        reason=type(exc).__name__,
                        elapsed=time.monotonic() - started,
                    )
                    raise
                event(
                    self.account,
                    "accounts",
                    "login",
                    "authenticated",
                    elapsed=time.monotonic() - started,
                )
                self.ready = False
                event(
                    self.account,
                    "validation",
                    "account",
                    "validated",
                    level="DEBUG",
                    client_version=self.version,
                    server=urlsplit(self.server).hostname,
                )
            if isinstance(self, Verified):
                await self._check_version()
            # Pełny odczyt przy każdym cyklu, również po wcześniejszym braku miasta.
            data = await self._read("startup")
            parts = wire.messages(data)
            read_at = time.monotonic()
            has_city = any(
                n == "CityDTO"
                and any(
                    bytes(v) == self.account.city.encode()
                    for k in (CityDTO.NAME, CityDTO.DEFINITION_ID)
                    for v in wire.Fields(raw).many(k)
                )
                for n, raw in parts
            )
            event(
                self.account,
                "validation",
                "startup",
                "Any",
                level="DEBUG",
                response_bytes=len(data),
                messages=len(parts),
                types=len({n for n, _ in parts}),
            )
            if isinstance(self, Verified) and not has_city:
                raise ProtocolError("incomplete")
            if not self.ready:
                await self._catalog()
            slots = None
            if self.compatible and (not self.ready or "TradeManager" in self.account.modules):
                slots = await self._trade_slots()
            if has_city:
                result = self.parse(data)
            else:
                # Oddzielna odpowiedź miasta nie daje prawa do zapisu.
                city = await self._read("city")
                result = wire.startup(data, self.account.city, self.design, fallback_city=city)
                event(self.account, "validation", "city", "CityDTO", level="DEBUG")
            self.ready = True
            if has_city:
                self.last_full = read_at
            if slots is not None:
                summary = self.book.summary() if self.book else {"trade_slots": slots}
                if isinstance(result, dict):
                    result.update(summary)
                else:
                    result = result.model_copy(update=summary)
            if isinstance(self, Verified) and self.compatible:
                if "TradeManager" in self.account.modules:
                    await self._market(data, result)
                    tradable = sorted(getattr(self.design, "rates", ()))
                    result = result.model_copy(update={"tradable": tradable})
                extra = list(collections.offers(result, self.account, self.book, time.time()))
                result = result.model_copy(update={"offers": result.offers + extra})
                self.current = result
            return result
        except SessionExpired:
            self._reset()
            raise
        except (Temporary, httpx.TimeoutException) as exc:
            if not self.ready:
                self._reset()
            if isinstance(exc, Temporary):
                raise
            raise Temporary() from exc
        except (ValueError, KeyError, httpx.DecodingError) as exc:
            raise ProtocolError("decode_failed") from exc

    async def execute(self, offer):
        raise Pause("NOT_SUPPORTED")

    async def reconcile(self, request_id, **kwargs):
        return None

    async def close(self):
        self._reset()
        await self.http.aclose()


class Verified(ReadOnly):
    """Obsługuje wyłącznie oferty utworzone z ostatniego pełnego odczytu."""

    capabilities = frozenset(OPERATIONS)

    def parse(self, data):
        self.current = None
        self.people = None
        if self.account.city != "City_Capital":
            raise Pause("version")
        state, people = production.prepare(data, self.design, self.account, time.time())
        if not self.compatible:
            # Miasto czytamy dalej, ale bez ofert nie powstanie żadne zlecenie.
            return state.model_copy(update={"offers": []})
        self.people = people
        self.current = state
        return state

    async def execute(self, offer):
        state = self.current
        if (
            self.account.mode != "execute"
            or self.account.provider != "eu_verified"
            or not self.session
            or not state
            or offer not in state.offers
            or not self.compatible
            or offer.operation not in self.capabilities
            or OPERATIONS[offer.operation][0] not in self.account.modules
        ):
            raise Pause("NOT_SUPPORTED")
        self.current = None
        rejected = dict(request_id=offer.request_id, operation=offer.operation, outcome="rejected")
        delay = self.account.min_interval - (time.monotonic() - self.previous)
        if delay > 0:
            await asyncio.sleep(delay)
        now = time.time()
        extra = offer.operation in collections.OPERATIONS
        fresh = (
            collections.offers(state, self.account, self.book, now)
            if extra
            else production.offers(state, self.account, now)
        )
        if (
            time.monotonic() - self.last_full > self.account.sync_interval
            or offer not in fresh
            or refusal(self.account, state, offer, now)
        ):
            return rejected
        if offer.operation in ("train", "produce"):
            count = len(offer.training_sizes) or offer.copies
            selected_at = [production.stamp() for _ in range(count)]
        else:
            selected_at = production.stamp() if offer.workers else None
        ts = production.stamp()
        headers = self._headers()
        headers["x-request-id"] = str(uuid.uuid4())
        try:
            reply = await self._request(
                offer.operation,
                "POST",
                self.server + "/game/" + OPERATIONS[offer.operation][1],
                headers=headers,
                content=collections.body(offer, ts, self.book, state, self.people)
                if extra
                else production.body(offer, self.people, ts, selected_at=selected_at),
            )
        except SessionExpired:
            self._reset()
            raise
        if reply.status_code == 202 or offer.operation == "buy" and market.gone(reply.content):
            return rejected
        try:
            return Pending(
                collections.evidence(reply.content, offer, state, self.book, self.people, ts)
                if extra
                else production.evidence(reply.content, offer, state, ts, people=self.people)
            )
        except (ProtocolError, UnicodeDecodeError) as exc:
            return self._unmatched(reply.content, offer, state, exc)

    def _unmatched(self, raw, offer, state, exc):
        """Serwer przyjął zapis, ale odpowiedź nie potwierdza wyniku. Rozstrzygnie to stan miasta."""
        result, proof, details = "check_state", None, {}
        if missing := production.overspent(raw, offer, state):
            result, details = "overspent", {"missing": missing}
        elif offer.operation == "collect_units":
            proof = collections.unit_checkpoint(offer, state)
            result, details = "check_units", {"expected": proof["expected"]}
        event(
            self.account,
            OPERATIONS[offer.operation][0],
            offer.operation,
            result,
            level="WARNING",
            reply_counts=collections.reply_counts(raw),
            **details,
        )
        if missing:
            raise Pause("overspent") from exc
        if not proof:
            raise Temporary() from exc
        return Pending(proof)

    async def reconcile(self, request_id, *, offer=None, proof=None):
        if not offer or offer.request_id != request_id or proof is None or self.current is None:
            return None
        if offer.operation in collections.OPERATIONS:
            return collections.verify(offer, proof, self.current, self.book)
        return production.verify(offer, proof, self.current)


def create_provider(account, password):
    factory = Verified if account.provider == "eu_verified" else ReadOnly
    return factory(account, password)
