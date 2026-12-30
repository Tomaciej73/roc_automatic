"""Klient regionu EU z osobnym dostawcą operacji zweryfikowanych."""

import asyncio
import re
import time
import uuid
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from rocbot.logging import event, mask
from rocbot.policies import refusal
from rocbot.providers import Pending, production, wire
from rocbot.validation import Pause, ProtocolError, SessionExpired, Temporary

PORTAL = "https://eu-play.riseofcultures.com"
GAME = "https://eu0.riseofcultures.com"
_DESIGN_LOCK = asyncio.Lock()
READS = frozenset({"startup", "city", "gamedesign", "trading/slots"})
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
        self.ready = False
        self.design = None
        self.design_checked = False
        self.previous = 0
        self.full_sync = True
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
                        raise Temporary(int(retry))
                    try:
                        delay = parsedate_to_datetime(retry).timestamp() - time.time()
                    except ValueError, OverflowError, TypeError:
                        delay = 0
                    raise Temporary(max(0, delay)) from None
                if status >= 500:
                    raise Temporary()
                if status == 401 and label in READS:
                    raise SessionExpired("session_expired")
                if status in (301, 302, 303, 307, 308) and label == "page":
                    return httpx.Response(status, headers=r.headers)
                if status != 200 and not (status == 202 and label in READS):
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
            raise Temporary() from exc
        finally:
            self.previous = time.monotonic()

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

    async def _read(self, operation):
        if operation not in READS or not self.session:
            raise Pause("NOT_SUPPORTED")
        headers = self._headers()
        return await self._read_with_retry(operation, headers)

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

    async def _read_with_retry(self, operation, headers):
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
                    "trading/slots": wire.field(1, production.stamp()),
                    "city": wire.city_request(self.account.city),
                    "gamedesign": wire.field(1, b"invalid"),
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
        if response.status_code == 202:
            code = wire.Fields(response.content).one(5, 0)
            if code == 555876709:
                raise SessionExpired("session_taken")
            raise Pause("read_declined")
        return response.content

    @property
    def needs_login(self):
        return self.session is None

    def _reset(self):
        self.session = None
        self.ready = False
        self.design = None
        self.design_checked = False
        self.full_sync = True
        self.last_full = 0
        self.http.cookies.clear()

    def parse(self, data):
        return wire.startup(data, self.account.city, self.design)

    async def sync(self):
        try:
            if self.session is None:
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
            if (
                not self.ready
                or self.full_sync
                or time.monotonic() - self.last_full >= self.account.sync_interval
            ):
                data = await self._read("startup")
                parts = wire.messages(data)
                self.last_full = time.monotonic()
                self.full_sync = any(
                    n == "CityDTO"
                    and any(
                        bytes(v) == self.account.city.encode()
                        for k in (3, 2)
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
                    types=len({name for name, _ in parts}),
                )
                if not self.design_checked and "CityOptimizer" in self.account.modules:
                    async with _DESIGN_LOCK:
                        design_data = await self._read("gamedesign")
                        try:
                            self.design = await asyncio.to_thread(wire.definitions, design_data)
                        except ProtocolError, ValueError:
                            event(
                                self.account,
                                "CityOptimizer",
                                "gamedesign",
                                "skipped",
                                level="WARNING",
                                reason="missing_building_definitions",
                            )
                        else:
                            event(
                                self.account,
                                "validation",
                                "gamedesign",
                                "BuildingDefinitionDTO",
                                level="DEBUG",
                                response_bytes=len(design_data),
                                count=len(self.design),
                            )
                        self.design_checked = True
                self.ready = True
                if self.full_sync:
                    result = self.parse(data)
                    if (
                        "TradeManager" in self.account.modules
                        and self.version == production.VERSION
                    ):
                        slots = wire.trade_slots(await self._read("trading/slots"))
                        event(
                            self.account,
                            "validation",
                            "trading/slots",
                            "validated",
                            level="DEBUG",
                            count=slots,
                        )
                        if isinstance(result, dict):
                            result["trade_slots"] = slots
                        else:
                            result = result.model_copy(update={"trade_slots": slots})
                    return result
                if isinstance(self, Verified):
                    raise ProtocolError("incomplete")
            result = wire.city_state(await self._read("city"), self.account.city, self.design)
            event(self.account, "validation", "city", "CityDTO", level="DEBUG")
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
        self.session = None
        await self.http.aclose()


class Verified(ReadOnly):
    """Obsługuje wyłącznie oferty utworzone z ostatniego pełnego odczytu."""

    capabilities = frozenset(production.PATHS)
    current = None
    people = None

    def parse(self, data):
        self.current = None
        if self.version != production.VERSION or self.account.city != "City_Capital":
            raise Pause("version")
        state, self.people = production.prepare(data, self.design, self.account, time.time())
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
            or self.version != production.VERSION
            or offer.operation not in self.capabilities
            or {"collect": "ResourceCollector", "produce": "ProductionManager"}[offer.operation]
            not in self.account.modules
        ):
            raise Pause("NOT_SUPPORTED")
        self.current = None
        delay = self.account.min_interval - (time.monotonic() - self.previous)
        if delay > 0:
            await asyncio.sleep(delay)
        now = time.time()
        if (
            time.monotonic() - self.last_full > self.account.sync_interval
            or offer not in production.offers(state, self.account, now)
            or refusal(self.account, state, offer, now)
        ):
            return dict(request_id=offer.request_id, operation=offer.operation, outcome="rejected")
        ts = production.stamp()
        headers = self._headers()
        headers["x-request-id"] = str(uuid.uuid4())
        reply = await self._request(
            offer.operation,
            "POST",
            self.server + "/game/" + production.PATHS[offer.operation],
            headers=headers,
            content=production.body(offer, self.people, ts),
        )
        return Pending(production.evidence(reply.content, offer, state, ts))

    async def reconcile(self, request_id, *, offer=None, proof=None):
        if not offer or offer.request_id != request_id or proof is None or self.current is None:
            return None
        return production.verify(offer, proof, self.current)


def create_provider(account, password):
    factory = Verified if account.provider == "eu_verified" else ReadOnly
    return factory(account, password)
