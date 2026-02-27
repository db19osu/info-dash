from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import feedparser
import httpx
from bs4 import BeautifulSoup

from ..db import Database
from ..models import NormalizedItem
from ..settings import SubstackConfig, SubstackFeedConfig
from ..utils import compact_text, parse_maybe_datetime


class SubstackConnector:
    def __init__(
        self,
        db: Database,
        config: SubstackConfig,
        session_cookie: str | None,
    ) -> None:
        self.db = db
        self.config = config
        self.session_cookie = session_cookie
        self._http = httpx.AsyncClient(timeout=20)

    async def close(self) -> None:
        await self._http.aclose()

    async def fetch_new(self) -> list[NormalizedItem]:
        if not self.config.enabled:
            return []

        collected: list[NormalizedItem] = []

        for feed in self.config.feeds:
            feed_items = await self._fetch_feed(feed)
            collected.extend(feed_items)

        if self.config.home_feed_endpoint:
            collected.extend(await self._fetch_home_feed(self.config.home_feed_endpoint))

        return sorted(collected, key=lambda i: i.normalized_created_at())

    async def _fetch_feed(self, feed: SubstackFeedConfig) -> list[NormalizedItem]:
        state_key = f"substack:feed:{feed.url}"
        previous_state = self.db.get_state(state_key)
        previous_ts = int(previous_state) if previous_state else None

        response_text: str | None = None
        headers = {}
        cookie = self._build_cookie_header()
        if cookie:
            headers["cookie"] = cookie

        try:
            response = await self._http.get(feed.url, headers=headers)
            response.raise_for_status()
            response_text = response.text
        except Exception:
            # Fall back to feedparser's native request logic.
            pass

        parsed = feedparser.parse(response_text or feed.url)
        entries = list(parsed.entries)
        if not entries:
            return []

        max_seen_ts = 0
        fresh_items: list[NormalizedItem] = []
        for entry in entries:
            created_dt = (
                parse_maybe_datetime(getattr(entry, "published", None))
                or parse_maybe_datetime(getattr(entry, "updated", None))
            )
            if not created_dt and getattr(entry, "published_parsed", None):
                created_dt = datetime.fromtimestamp(
                    int(datetime(*entry.published_parsed[:6], tzinfo=timezone.utc).timestamp()),
                    tz=timezone.utc,
                )
            if not created_dt and getattr(entry, "updated_parsed", None):
                created_dt = datetime.fromtimestamp(
                    int(datetime(*entry.updated_parsed[:6], tzinfo=timezone.utc).timestamp()),
                    tz=timezone.utc,
                )
            if not created_dt:
                created_dt = datetime.now(timezone.utc)

            created_ts = int(created_dt.timestamp())
            max_seen_ts = max(max_seen_ts, created_ts)

            if previous_ts is not None and created_ts <= previous_ts:
                continue

            summary_html = getattr(entry, "summary", "") or ""
            summary = BeautifulSoup(summary_html, "html.parser").get_text(" ", strip=True)

            external_id = str(getattr(entry, "id", None) or getattr(entry, "link", None) or f"{feed.url}:{created_ts}")
            fresh_items.append(
                NormalizedItem(
                    source="substack",
                    external_id=external_id,
                    author=feed.name,
                    title=getattr(entry, "title", None),
                    text=compact_text(summary or getattr(entry, "title", "") or "(No summary)"),
                    url=getattr(entry, "link", None),
                    created_at=created_dt,
                    metadata={
                        "feed_name": feed.name,
                        "feed_url": feed.url,
                    },
                )
            )

        if previous_ts is None:
            # Prime cursor on first run; user requested only new data.
            if max_seen_ts:
                self.db.set_state(state_key, str(max_seen_ts))
            return []

        if max_seen_ts and (previous_ts is None or max_seen_ts > previous_ts):
            self.db.set_state(state_key, str(max_seen_ts))

        return fresh_items

    async def _fetch_home_feed(self, endpoint: str) -> list[NormalizedItem]:
        cookie = self._build_cookie_header()
        if not cookie:
            return []

        state_key = "substack:homefeed"
        previous_state = self.db.get_state(state_key)
        previous_ts = int(previous_state) if previous_state else None

        response = await self._http.get(endpoint, headers={"cookie": cookie})
        response.raise_for_status()
        payload = response.json()

        records = self._extract_home_items(payload)
        max_seen_ts = 0
        fresh_items: list[NormalizedItem] = []
        for rec in records:
            created_dt = (
                parse_maybe_datetime(rec.get("published_at"))
                or parse_maybe_datetime(rec.get("post_date"))
                or parse_maybe_datetime(rec.get("created_at"))
                or datetime.now(timezone.utc)
            )
            created_ts = int(created_dt.timestamp())
            max_seen_ts = max(max_seen_ts, created_ts)
            if previous_ts is not None and created_ts <= previous_ts:
                continue

            publication = rec.get("publication") or {}
            author = (
                publication.get("name")
                or rec.get("author_name")
                or rec.get("writer")
                or "Substack"
            )
            external_id = str(rec.get("id") or rec.get("post_id") or rec.get("url") or f"home:{created_ts}")
            text = rec.get("subtitle") or rec.get("description") or rec.get("title") or "(No excerpt)"

            fresh_items.append(
                NormalizedItem(
                    source="substack",
                    external_id=external_id,
                    author=author,
                    title=rec.get("title"),
                    text=compact_text(str(text)),
                    url=rec.get("canonical_url") or rec.get("url"),
                    created_at=created_dt,
                    metadata={"mode": "home_feed", "publication": publication},
                )
            )

        if previous_ts is None:
            if max_seen_ts:
                self.db.set_state(state_key, str(max_seen_ts))
            return []

        if max_seen_ts and (previous_ts is None or max_seen_ts > previous_ts):
            self.db.set_state(state_key, str(max_seen_ts))

        return fresh_items

    def _extract_home_items(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]

        if not isinstance(payload, dict):
            return []

        for key in ("items", "posts", "feed", "results"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]

        return []

    def _build_cookie_header(self) -> str | None:
        if not self.session_cookie:
            return None
        cookie = self.session_cookie.strip()
        if not cookie:
            return None
        if "=" in cookie and ";" in cookie:
            return cookie
        if cookie.startswith("substack.sid="):
            return cookie
        return f"substack.sid={cookie}"
