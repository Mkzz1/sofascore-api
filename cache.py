"""SQLite cache with TTL per endpoint using aiosqlite."""

import asyncio
import json
import time

import aiosqlite

DB_PATH = "cache.db"

TTL = {
    "lineups": 21600,     # 6 hours
    "incidents": 86400,   # 24 hours
    "squad": 604800,      # 7 days
    "search": 3600,       # 1 hour
}


class CacheDB:
    def __init__(self):
        self._db: aiosqlite.Connection | None = None
        self._write_lock = asyncio.Lock()

    async def init(self):
        self._db = await aiosqlite.connect(DB_PATH)
        await self._db.execute(
            """CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                created_at REAL NOT NULL
            )"""
        )
        await self._db.commit()

    async def get(self, key: str, ttl_seconds: int) -> dict | None:
        cursor = await self._db.execute(
            "SELECT value, created_at FROM cache WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        if row is None:
            return None

        value, created_at = row
        if time.time() - created_at > ttl_seconds:
            async with self._write_lock:
                await self._db.execute("DELETE FROM cache WHERE key = ?", (key,))
                await self._db.commit()
            return None

        return json.loads(value)

    async def set(self, key: str, value: dict):
        async with self._write_lock:
            await self._db.execute(
                "INSERT OR REPLACE INTO cache (key, value, created_at) VALUES (?, ?, ?)",
                (key, json.dumps(value), time.time()),
            )
            await self._db.commit()

    async def size(self) -> int:
        cursor = await self._db.execute("SELECT COUNT(*) FROM cache")
        row = await cursor.fetchone()
        return row[0]

    async def cleanup(self):
        max_ttl = 604800  # 7 days
        async with self._write_lock:
            await self._db.execute(
                "DELETE FROM cache WHERE created_at < ?", (time.time() - max_ttl,)
            )
            await self._db.commit()
