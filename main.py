"""FastAPI microservice that proxies and caches Sofascore's public API."""

import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query

import scraper
from cache import CacheDB, TTL

load_dotenv()

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

cache = CacheDB()
last_fetch_time: str | None = None

TOURNAMENT_IDS = {
    "PL":  {"id": 17, "season_id": 61627},
    "PD":  {"id": 8,  "season_id": 61643},
    "BL1": {"id": 35, "season_id": 63516},
    "SA":  {"id": 23, "season_id": 61644},
    "FL1": {"id": 34, "season_id": 61645},
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    await cache.init()
    log.info("Cache initialized")
    yield
    await scraper.close_client()
    log.info("Client closed")


app = FastAPI(title="Sofascore API Proxy", version="1.0.0", lifespan=lifespan)


async def verify_api_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")):
    secret = os.getenv("SECRET_KEY")
    if not secret or x_api_key != secret:
        raise HTTPException(status_code=401, detail="Invalid API key")


def _response(data: dict | None, cached: bool, fetched_at: str | None = None):
    return {"data": data, "cached": cached, "fetched_at": fetched_at}


def _update_fetch_time():
    global last_fetch_time
    last_fetch_time = datetime.now(timezone.utc).isoformat()


@app.get("/health")
async def health():
    secret = os.getenv("SECRET_KEY", "")
    return {
        "status": "ok",
        "cache_size": await cache.size(),
        "last_fetch": last_fetch_time,
        "key_hint": f"{secret[:4]}...{secret[-4:]}" if len(secret) > 8 else "NOT_SET",
    }


@app.get("/lineups/{match_id}", dependencies=[Depends(verify_api_key)])
async def get_lineups(match_id: int):
    key = f"lineups:{match_id}"
    cached = await cache.get(key, TTL["lineups"])
    if cached is not None:
        return _response(cached, cached=True, fetched_at=last_fetch_time)

    data = await scraper.fetch_lineups(match_id)
    if data is not None:
        await cache.set(key, data)
        _update_fetch_time()
    return _response(data, cached=False, fetched_at=last_fetch_time)


@app.get("/incidents/{match_id}", dependencies=[Depends(verify_api_key)])
async def get_incidents(match_id: int):
    key = f"incidents:{match_id}"
    cached = await cache.get(key, TTL["incidents"])
    if cached is not None:
        return _response(cached, cached=True, fetched_at=last_fetch_time)

    data = await scraper.fetch_incidents(match_id)
    if data is not None:
        await cache.set(key, data)
        _update_fetch_time()
    return _response(data, cached=False, fetched_at=last_fetch_time)


@app.get("/squad/{team_id}", dependencies=[Depends(verify_api_key)])
async def get_squad(team_id: int):
    key = f"squad:{team_id}"
    cached = await cache.get(key, TTL["squad"])
    if cached is not None:
        return _response(cached, cached=True, fetched_at=last_fetch_time)

    data = await scraper.fetch_squad(team_id)
    if data is not None:
        await cache.set(key, data)
        _update_fetch_time()
    return _response(data, cached=False, fetched_at=last_fetch_time)


@app.get("/search/match", dependencies=[Depends(verify_api_key)])
async def search_match(
    home: str = Query(...),
    away: str = Query(...),
    date: str = Query(...),
    league: str = Query(...),
):
    if league not in TOURNAMENT_IDS:
        raise HTTPException(status_code=400, detail="Unknown league")

    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format, use YYYY-MM-DD")

    key = f"search:{league}:{date}:{home.lower()}:{away.lower()}"
    cached = await cache.get(key, TTL["search"])
    if cached is not None:
        return _response(cached, cached=True, fetched_at=last_fetch_time)

    events_data = await scraper.fetch_events_by_date(date)
    if events_data is None:
        return _response(None, cached=False, fetched_at=last_fetch_time)

    _update_fetch_time()
    target_id = TOURNAMENT_IDS[league]["id"]
    home_lower = home.lower()
    away_lower = away.lower()

    for event in events_data.get("events", []):
        tournament = event.get("tournament", {})
        unique = tournament.get("uniqueTournament", {})
        if unique.get("id") != target_id:
            continue

        h = event.get("homeTeam", {})
        a = event.get("awayTeam", {})
        h_match = home_lower in h.get("name", "").lower() or home_lower in h.get("shortName", "").lower()
        a_match = away_lower in a.get("name", "").lower() or away_lower in a.get("shortName", "").lower()

        if h_match and a_match:
            await cache.set(key, event)
            return _response(event, cached=False, fetched_at=last_fetch_time)

    return _response(None, cached=False, fetched_at=last_fetch_time)
