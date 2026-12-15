"""取得請求的真實來源 IP，供限流與 log 共用。

不能直接用 scope["client"]：`--forwarded-allow-ips='*'` 之下，uvicorn 採用的是
X-Forwarded-For 最左邊的值，而 Render 會保留呼叫端自己帶的 X-Forwarded-For、只把
真實 IP 接在後面。每次換一個假 IP 就能繞過登入限流，log 也會記到假的來源。

CF-Connecting-IP 由 Render 前面的 Cloudflare 設定，呼叫端無法自己指定。只在
production 採用：其他環境前面沒有 Cloudflare，它反而是可以任意填寫的值。
若之後搬離 Render，或讓流量不經過 Cloudflare，這裡必須跟著改。
"""

import ipaddress

from starlette.datastructures import Headers
from starlette.types import Scope

from app.core.config import settings

_CONNECTING_IP_HEADER = "cf-connecting-ip"


def resolve_client_ip(scope: Scope) -> str | None:
    if settings.is_production:
        value = Headers(scope=scope).get(_CONNECTING_IP_HEADER, "").strip()
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            # 平台內部的請求可能沒有這個 header，沿用 uvicorn 解析的來源
            pass

    client = scope.get("client")
    return client[0] if client else None
