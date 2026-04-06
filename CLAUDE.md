# CLAUDE.md — sofascore-api

## What this is

FastAPI microservice that proxies and caches Sofascore's public API. Sits between my ML pipeline (oddsly.app) and Sofascore. Deployed on Railway.app.

## Tech stack

- Python 3.11, FastAPI, httpx (async), aiosqlite, SQLite for cache
- No Redis, no Postgres, no Docker — keep it simple

## Project structure

```
sofascore-api/
├── main.py           ← FastAPI app, endpoints, auth
├── scraper.py        ← Sofascore fetching (httpx async, 1 req/sec rate limit)
├── cache.py          ← SQLite cache with TTL per endpoint
├── requirements.txt
├── railway.toml
├── Procfile
├── .env              ← SECRET_KEY (not committed)
└── .gitignore
```

## How to run locally

```bash
cp .env.example .env   # set SECRET_KEY
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

## How to test

```bash
curl http://localhost:8000/health
curl http://localhost:8000/lineups/12345678 -H "X-API-Key: YOUR_KEY"
curl http://localhost:8000/squad/42 -H "X-API-Key: YOUR_KEY"
curl "http://localhost:8000/search/match?home=arsenal&away=chelsea&date=2025-03-30&league=PL" -H "X-API-Key: YOUR_KEY"
```

## Key design rules

1. **Never return 500.** If Sofascore returns 403/404/429 or any error, return `{"data": null, "cached": false}` with HTTP 200.
2. **Cache only successes.** If scraper returns None, don't cache it.
3. **Rate limit: 1 req/sec to Sofascore.** Use asyncio.Lock + sleep. This is global across all endpoints.
4. **Auth on all endpoints except /health.** Header: `X-API-Key`. Checked against `SECRET_KEY` env var.
5. **No CORS.** Server-to-server only.
6. **SQLite cache resets on Railway redeploy.** That's fine — it's just a cache.

## Cache TTLs

- lineups: 6 hours
- incidents: 24 hours
- squad: 7 days
- search: 1 hour

## Sofascore API details

Base: `https://api.sofascore.com/api/v1`

Required headers on every request:
```
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36
Referer: https://www.sofascore.com/
Accept: application/json
```

Endpoints used:
- `/event/{match_id}/lineups`
- `/event/{match_id}/incidents`
- `/team/{team_id}/players`
- `/sport/football/scheduled-events/{YYYY-MM-DD}` (for search — filter by tournament + team names)

## League mapping

```python
TOURNAMENT_IDS = {
    "PL":  {"id": 17, "season_id": 61627},
    "PD":  {"id": 8,  "season_id": 61643},
    "BL1": {"id": 35, "season_id": 63516},
    "SA":  {"id": 23, "season_id": 61644},
    "FL1": {"id": 34, "season_id": 61645},
}
```

## Search endpoint logic

`/search/match?home=X&away=Y&date=YYYY-MM-DD&league=PL`

Fetches all football events for that date from Sofascore, filters by tournament ID and fuzzy team name match (lowercased `in` check on team shortName/name). Returns first match found or `{"data": null}`.

## Deployment

- Railway.app, auto-deploy from GitHub `sofascore-api` repo
- Env vars on Railway: `SECRET_KEY`, `PORT=8000`
- Build: nixpacks auto-detects Python
- Start: `uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}`

## Common issues

- **Sofascore 403**: They sometimes block. Add `Accept-Language: en-US,en;q=0.9` header. If persistent, may need rotating User-Agent.
- **aiosqlite concurrent writes**: Use a write lock in cache.py.
- **Search can't find match**: Sofascore uses UTC dates. Try date ±1 day.
- **season_id outdated**: These change each season. Check Sofascore for current values if endpoints return empty.

## MCP servers available

- Playwright MCP — use for testing Sofascore responses in browser, Railway dashboard deployment
