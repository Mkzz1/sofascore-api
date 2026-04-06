"""Sofascore fetching module with curl_cffi async and 1 req/sec rate limit."""

import asyncio
import logging
import time

from curl_cffi.requests import AsyncSession

log = logging.getLogger(__name__)

BASE_URL = "https://api.sofascore.com/api/v1"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Referer": "https://www.sofascore.com/",
    "Accept": "application/json",
    "Accept-Language": "en-US,en;q=0.9",
}

_client: AsyncSession | None = None
_rate_lock = asyncio.Lock()
_last_request: float = 0.0


async def get_client() -> AsyncSession:
    global _client
    if _client is None:
        _client = AsyncSession(
            impersonate="chrome",
            timeout=15,
            headers=HEADERS,
        )
    return _client


async def _rate_limited_get(url: str) -> dict | None:
    global _last_request
    async with _rate_lock:
        now = time.time()
        wait = max(0.0, 1.0 - (now - _last_request))
        if wait > 0:
            await asyncio.sleep(wait)
        _last_request = time.time()

    client = await get_client()
    try:
        resp = await client.get(url)
    except Exception as exc:
        log.warning("Request error for %s: %s", url, exc)
        return None

    if resp.status_code == 200:
        return resp.json()

    log.warning("Sofascore %d for %s", resp.status_code, url)
    return None


async def fetch_lineups(match_id: int) -> dict | None:
    return await _rate_limited_get(f"{BASE_URL}/event/{match_id}/lineups")


async def fetch_incidents(match_id: int) -> dict | None:
    return await _rate_limited_get(f"{BASE_URL}/event/{match_id}/incidents")


async def fetch_squad(team_id: int) -> dict | None:
    return await _rate_limited_get(f"{BASE_URL}/team/{team_id}/players")


async def fetch_events_by_date(date: str) -> dict | None:
    return await _rate_limited_get(f"{BASE_URL}/sport/football/scheduled-events/{date}")


async def close_client():
    global _client
    if _client is not None:
        await _client.close()
        _client = None
