"""HTTP-клієнт публічного API Прозорро з обмеженням частоти і повторами."""

import asyncio
import random
from typing import Any

import httpx

RETRY_STATUSES = {408, 409, 412, 425, 429, 500, 502, 503, 504}


class TenderNotFound(Exception):
    """Тендера немає в API (404 або 410)."""


class ApiUnavailable(Exception):
    """API не відповів коректно після всіх повторів."""


class RateLimiter:
    """Розподіляє запити рівномірно, не більше max_rps на секунду."""

    def __init__(self, max_rps: float):
        self._interval = 1 / max_rps
        self._next_at = 0.0

    async def wait(self) -> None:
        now = asyncio.get_running_loop().time()
        at = max(now, self._next_at)
        self._next_at = at + self._interval
        await asyncio.sleep(at - now)


class ProzorroClient:
    def __init__(
        self,
        base_url: str,
        max_rps: float = 10,
        attempts: int = 6,
        backoff: float = 1.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._base_url = base_url.rstrip("/")
        self._limiter = RateLimiter(max_rps)
        self._attempts = attempts
        self._backoff = backoff
        # Один клієнт на весь запуск: API прив'язує сесію до сервера через cookie.
        self._http = httpx.AsyncClient(
            timeout=httpx.Timeout(60, connect=15),
            headers={"User-Agent": "tender-advisor/0.1"},
            follow_redirects=True,
            transport=transport,
        )

    async def __aenter__(self) -> "ProzorroClient":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._http.aclose()

    async def feed_page(self, offset: str, limit: int = 1000) -> tuple[list[dict], str | None]:
        """Сторінка стрічки змін і offset наступної сторінки."""
        body = await self._get(
            "/tenders",
            {"offset": offset, "limit": limit, "opt_fields": "procurementMethodType,status"},
        )
        next_offset = (body.get("next_page") or {}).get("offset")
        return body["data"], str(next_offset) if next_offset else None

    async def tender(self, tender_id: str) -> dict[str, Any]:
        return (await self._get(f"/tenders/{tender_id}"))["data"]

    async def _get(self, path: str, params: dict | None = None) -> dict[str, Any]:
        error = ""
        for attempt in range(self._attempts):
            await self._limiter.wait()
            retry_after = 0.0
            try:
                response = await self._http.get(self._base_url + path, params=params)
                if response.status_code in (404, 410):
                    raise TenderNotFound(path)
                if response.status_code not in RETRY_STATUSES:
                    response.raise_for_status()
                    body = response.json()
                    if isinstance(body, dict) and "data" in body:
                        return body
                    error = "у відповіді немає поля data"
                else:
                    error = f"HTTP {response.status_code}"
                    value = response.headers.get("Retry-After", "")
                    retry_after = float(value) if value.isdigit() else 0.0
            except httpx.HTTPStatusError as exc:
                raise ApiUnavailable(f"{path}: HTTP {exc.response.status_code}") from exc
            except (httpx.TransportError, httpx.DecodingError, ValueError) as exc:
                error = f"{type(exc).__name__}: {exc}"
            if attempt + 1 < self._attempts:
                pause = self._backoff * 2**attempt * random.uniform(0.75, 1.25)
                await asyncio.sleep(max(pause, retry_after))
        raise ApiUnavailable(f"{path}: {error}")
