import asyncio
import time

import httpx
import pytest
from pydantic import SecretStr

from rocbot.protocol.names import SoftErrorType
from rocbot.providers.eu import GAME, PORTAL, ReadOnly, checked_url
from rocbot.providers.wire import Fields, city_state, decode, definitions, field, messages
from rocbot.validation import Pause, ProtocolError, SessionExpired, Temporary, snapshot


def wrap(kind, body):
    return field(1, field(1, b"type.googleapis.com/" + kind) + field(2, body))


def city():
    b = (
        field(1, field(1, field(1, b"item")))
        + field(2, b"farm")
        + field(5, 2)
        + field(9, 1)
        + field(18, 4)
    )
    b += field(21, field(2, 300)) + field(21, field(2, 2**64 - 20))
    return wrap(b"CityDTO", field(3, b"City_Capital") + field(4, b))


def design():
    d = field(1, b"farm") + field(3, 2) + field(4, 3) + field(11, field(1, 200))
    return wrap(b"Test", field(2, Fields(wrap(b"BuildingDefinitionDTO", d)).one(1)))


@pytest.mark.parametrize(
    "raw", [b"\x00", b"\x03", b"\x08", b"\x0a\x02\x00", b"\x80" * 11, b"\x09", b"\x0d"]
)
def test_bad_wire(raw):
    with pytest.raises(ProtocolError):
        list(decode(raw))


def test_wire_roundtrip(account):
    assert field(3, b"A") == b"\x1a\x01A" and field(2, 150) == b"\x10\x96\x01"
    assert field(1, 0) == b""
    assert messages(city())[0][0] == "CityDTO"
    state = snapshot(city_state(city(), "City_Capital", definitions(design())), account)
    b = state.buildings[0]
    assert (b.uid, b.culture, b.width, b.height, b.full_at, b.level) == ("item", 280, 3, 2, 200, 4)
    assert state.resources is None and state.production is None and state.workers is None


@pytest.mark.parametrize(
    "raw", [b"", wrap(b"Unknown", b""), wrap(b"CityDTO", b""), city() + city()]
)
def test_wrong_city(raw):
    with pytest.raises(ProtocolError):
        city_state(raw, "City_Capital")


@pytest.mark.parametrize(
    "url",
    [
        "http://eu0.riseofcultures.com",
        "https://example.org",
        "https://eu0.riseofcultures.com.evil.org",
        "https://x@eu0.riseofcultures.com",
        "https://eu0.riseofcultures.com:444",
        "https://eu0.riseofcultures.com/?x=test",
        None,
    ],
)
def test_destinations(url):
    with pytest.raises(ProtocolError):
        checked_url(url)


def portal(req):
    if str(req.url) == PORTAL + "/":
        return httpx.Response(200, text="landing")
    if req.url.path == "/api/login":
        return httpx.Response(200, json={"redirectUrl": GAME + "/browser-session/?token=sample"})
    if req.url.path == "/browser-session/":
        return httpx.Response(302, headers={"location": "/"})
    if str(req.url) == GAME + "/":
        return httpx.Response(200, text='clientVersion="1.2.3"')
    if req.url.path == "/core/api/account/play":
        return httpx.Response(200, json={"url": GAME, "worldId": "W", "sessionId": "testonly"})
    raise AssertionError


@pytest.fixture
def instant(monkeypatch):
    async def skip(*args):
        return None

    monkeypatch.setattr(asyncio, "sleep", skip)


@pytest.mark.usefixtures("instant")
async def test_readonly(account):
    calls = []
    ids = set()

    def handler(req):
        calls.append(req.url.path)
        if not req.url.path.startswith("/game/"):
            return portal(req)
        assert req.headers["x-auth-token"] == "testonly"
        ids.add(req.headers["x-request-id"])
        if req.url.path == "/game/startup":
            return httpx.Response(200, content=wrap(b"Test", b""))
        if req.url.path == "/game/gamedesign":
            assert req.content == field(1, b"invalid")
            return httpx.Response(200, content=design())
        assert req.url.path == "/game/city"
        assert Fields(req.content).text(3) == "City_Capital"
        assert abs(Fields(Fields(req.content).one(2)).number(1) - time.time()) < 2
        return httpx.Response(200, content=city())

    client = ReadOnly(account, SecretStr("test-pass"), httpx.MockTransport(handler))
    for _ in range(2):
        state = await client.sync()
        assert snapshot(state, account).buildings[0].culture == 280
    for method in (client._read, client.execute):
        with pytest.raises(Pause, match="NOT_SUPPORTED"):
            await method("other")
    await client.close()
    assert calls.count("/api/login") == 1 and len(ids) == 5
    assert calls.count("/game/startup") == 2


@pytest.mark.usefixtures("instant")
@pytest.mark.parametrize(
    ("status", "raw", "exception"),
    [
        (401, b"", SessionExpired),
        (417, b"", SessionExpired),
        (202, field(5, SoftErrorType.REQUEST_SESSION_EXPIRED), SessionExpired),
        (202, field(5, SoftErrorType.REQUEST_CLIENT_OUT_OF_DATE), SessionExpired),
        (202, field(5, SoftErrorType.REQUEST_CONCURRENCY_TIMEOUT), Temporary),
        (202, field(5, SoftErrorType.GENERAL_UNKNOWN), Temporary),
        (202, b"", Temporary),
        (202, field(5, SoftErrorType.FEATURE_FLAG_FEATURE_DISABLED), Pause),
        (403, b"", Pause),
        (408, b"", Temporary),
        (429, b"", Temporary),
        (503, b"", Temporary),
        (200, b"<html>captcha", Pause),
        (200, b"invalid", ProtocolError),
    ],
)
async def test_status(account, status, raw, exception):
    def handler(req):
        if req.url.path.startswith("/game/"):
            return httpx.Response(status, content=raw)
        return portal(req)

    client = ReadOnly(account, SecretStr("test-pass"), httpx.MockTransport(handler))
    with pytest.raises(exception) as caught:
        await client.sync()
    # SessionExpired i ProtocolError dziedziczą po Pause, więc porównujemy dokładny typ.
    assert caught.type is exception
    await client.close()


@pytest.mark.usefixtures("instant")
async def test_timeout_read_only(account):
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if req.url.path.startswith("/game/"):
            raise httpx.ReadTimeout("sensitive data")
        return portal(req)

    client = ReadOnly(account, SecretStr("test-pass"), httpx.MockTransport(handler))
    with pytest.raises(Temporary):
        await client.sync()
    await client.close()
    assert calls.count("/game/startup") == 2 and calls.count("/api/login") == 1


@pytest.mark.usefixtures("instant")
async def test_wrong_world(account):
    client = ReadOnly(
        account.model_copy(update={"world": "wrong"}),
        SecretStr("test-pass"),
        httpx.MockTransport(portal),
    )
    with pytest.raises(Pause, match="world_mismatch"):
        await client.sync()
    await client.close()
