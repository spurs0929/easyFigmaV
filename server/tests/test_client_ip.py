"""限流與 log 使用的來源 IP 不能由呼叫端指定。

測試外層包了與 Dockerfile 相同設定的 ProxyHeadersMiddleware：偽造之所以成立，正是
因為 `--forwarded-allow-ips='*'` 會採用 X-Forwarded-For 最左邊的值。不包的話，
假 header 根本不會生效，測試在修正前也會通過。
"""

from collections.abc import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.core import logging as app_logging
from app.core import request_context
from app.core.config import settings
from app.main import app

LIMIT = settings.auth_rate_limit_attempts


@pytest_asyncio.fixture
async def proxied(client: AsyncClient) -> AsyncGenerator[AsyncClient, None]:
    """經過代理 header 處理的 client。依賴 `client` 是為了沿用它的 get_db 覆寫。"""
    transport = ASGITransport(app=ProxyHeadersMiddleware(app, trusted_hosts="*"))
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def production(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "environment", "production")


@pytest.fixture
def logged_ips(monkeypatch: pytest.MonkeyPatch) -> list[str | None]:
    """記下每個請求綁進 log 的 client_ip。"""
    seen: list[str | None] = []

    def _record(value: str | None) -> None:
        seen.append(value)
        app_logging.bind_client_ip(value)

    monkeypatch.setattr(request_context, "bind_client_ip", _record)
    return seen


async def _login(client: AsyncClient, *, forwarded: str, connecting: str | None = None) -> int:
    headers = {"X-Forwarded-For": forwarded}
    if connecting is not None:
        headers["CF-Connecting-IP"] = connecting
    response = await client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "wrong-password"},
        headers=headers,
    )
    return response.status_code


async def test_forged_forwarded_for_does_not_bypass_login_limit(proxied, production):
    statuses = [
        await _login(proxied, forwarded=f"10.0.0.{i}, 198.51.100.7", connecting="198.51.100.7")
        for i in range(LIMIT + 1)
    ]

    assert statuses == [401] * LIMIT + [429]


async def test_different_clients_do_not_share_the_limit(proxied, production):
    for _ in range(LIMIT + 1):
        blocked = await _login(proxied, forwarded="198.51.100.7", connecting="198.51.100.7")
    assert blocked == 429

    assert await _login(proxied, forwarded="198.51.100.8", connecting="198.51.100.8") == 401


async def test_connecting_ip_header_is_ignored_outside_production(proxied):
    """本機前面沒有 Cloudflare，這個 header 就只是呼叫端自己填的值。"""
    statuses = [
        await _login(proxied, forwarded="198.51.100.7", connecting=f"10.0.0.{i}")
        for i in range(LIMIT + 1)
    ]

    assert statuses == [401] * LIMIT + [429]


async def test_log_records_the_real_client_ip(proxied, production, logged_ips):
    await proxied.get(
        "/api/projects",
        headers={
            "X-Forwarded-For": "203.0.113.9, 198.51.100.7",
            "CF-Connecting-IP": "198.51.100.7",
        },
    )

    assert logged_ips == ["198.51.100.7"]


@pytest.mark.parametrize("connecting", [None, "", "not-an-ip"])
async def test_falls_back_when_connecting_ip_is_unusable(
    proxied, production, logged_ips, connecting
):
    """平台內部的請求可能不經過 Cloudflare，沒有合法的值時沿用原本的來源。"""
    headers = {"X-Forwarded-For": "198.51.100.7"}
    if connecting is not None:
        headers["CF-Connecting-IP"] = connecting
    await proxied.get("/api/projects", headers=headers)

    assert logged_ips == ["198.51.100.7"]
