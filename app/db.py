from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .models import NormalizedItem


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._lock = threading.Lock()

    def init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    author TEXT NOT NULL,
                    title TEXT,
                    text TEXT NOT NULL,
                    url TEXT,
                    created_at TEXT NOT NULL,
                    created_at_ts INTEGER NOT NULL,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    inserted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(source, external_id)
                );

                CREATE INDEX IF NOT EXISTS idx_items_source_created_at
                    ON items(source, created_at_ts DESC);

                CREATE TABLE IF NOT EXISTS bookmarks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    item_id INTEGER NOT NULL UNIQUE,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(item_id) REFERENCES items(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS keyword_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    keyword TEXT NOT NULL,
                    source_filter TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(keyword, source_filter)
                );

                CREATE TABLE IF NOT EXISTS price_watches (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    market TEXT NOT NULL,
                    reference TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    threshold REAL NOT NULL,
                    label TEXT,
                    active INTEGER NOT NULL DEFAULT 1,
                    last_state TEXT,
                    last_price REAL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS triggered_alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    url TEXT,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    seen INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_alerts_seen_created
                    ON triggered_alerts(seen, id DESC);

                CREATE TABLE IF NOT EXISTS source_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS connector_status (
                    source TEXT PRIMARY KEY,
                    last_success_at TEXT,
                    last_error_at TEXT,
                    last_error TEXT,
                    last_count INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def insert_items(self, items: Iterable[NormalizedItem]) -> list[dict[str, Any]]:
        inserted_ids: list[int] = []
        with self._lock:
            for item in items:
                created = item.normalized_created_at()
                created_iso = created.isoformat()
                created_ts = int(created.timestamp())
                try:
                    cur = self._conn.execute(
                        """
                        INSERT INTO items (
                            source, external_id, author, title, text, url,
                            created_at, created_at_ts, metadata_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            item.source,
                            item.external_id,
                            item.author,
                            item.title,
                            item.text,
                            item.url,
                            created_iso,
                            created_ts,
                            json.dumps(item.metadata, ensure_ascii=True),
                        ),
                    )
                    inserted_ids.append(int(cur.lastrowid))
                except sqlite3.IntegrityError:
                    continue

            if inserted_ids:
                self._conn.commit()
                placeholder = ",".join("?" for _ in inserted_ids)
                rows = self._conn.execute(
                    f"""
                    SELECT i.*, CASE WHEN b.item_id IS NULL THEN 0 ELSE 1 END AS bookmarked
                    FROM items i
                    LEFT JOIN bookmarks b ON b.item_id = i.id
                    WHERE i.id IN ({placeholder})
                    ORDER BY i.created_at_ts DESC, i.id DESC
                    """,
                    inserted_ids,
                ).fetchall()
                return [self._row_to_item(row) for row in rows]

            return []

    def get_timeline(self, source: str = "all", limit: int = 300) -> list[dict[str, Any]]:
        source = (source or "all").lower()
        with self._lock:
            if source == "all":
                rows = self._conn.execute(
                    """
                    SELECT i.*, CASE WHEN b.item_id IS NULL THEN 0 ELSE 1 END AS bookmarked
                    FROM items i
                    LEFT JOIN bookmarks b ON b.item_id = i.id
                    ORDER BY i.created_at_ts DESC, i.id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT i.*, CASE WHEN b.item_id IS NULL THEN 0 ELSE 1 END AS bookmarked
                    FROM items i
                    LEFT JOIN bookmarks b ON b.item_id = i.id
                    WHERE i.source = ?
                    ORDER BY i.created_at_ts DESC, i.id DESC
                    LIMIT ?
                    """,
                    (source, limit),
                ).fetchall()

        return [self._row_to_item(row) for row in rows]

    def get_bookmarks(self, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT i.*, 1 AS bookmarked
                FROM bookmarks b
                JOIN items i ON i.id = b.item_id
                ORDER BY b.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._row_to_item(row) for row in rows]

    def add_bookmark(self, item_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO bookmarks(item_id) VALUES (?)",
                (item_id,),
            )
            self._conn.commit()

    def remove_bookmark(self, item_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM bookmarks WHERE item_id = ?", (item_id,))
            self._conn.commit()

    def add_keyword_alert(self, keyword: str, source_filter: str | None) -> dict[str, Any]:
        normalized = keyword.strip().lower()
        if not normalized:
            raise ValueError("Keyword cannot be empty")
        source = source_filter.strip().lower() if source_filter else None
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO keyword_alerts(keyword, source_filter) VALUES (?, ?)",
                (normalized, source),
            )
            self._conn.commit()
            row = self._conn.execute(
                """
                SELECT id, keyword, source_filter, created_at
                FROM keyword_alerts
                WHERE keyword = ? AND source_filter IS ?
                """,
                (normalized, source),
            ).fetchone()
        return dict(row) if row else {"keyword": normalized, "source_filter": source}

    def list_keyword_alerts(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, keyword, source_filter, created_at FROM keyword_alerts ORDER BY id DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_keyword_alert(self, alert_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM keyword_alerts WHERE id = ?", (alert_id,))
            self._conn.commit()

    def add_price_watch(
        self,
        market: str,
        reference: str,
        direction: str,
        threshold: float,
        label: str | None,
    ) -> dict[str, Any]:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO price_watches(market, reference, direction, threshold, label)
                VALUES (?, ?, ?, ?, ?)
                """,
                (market, reference, direction, threshold, label),
            )
            self._conn.commit()
            watch_id = int(cur.lastrowid)
            row = self._conn.execute(
                """
                SELECT id, market, reference, direction, threshold, label,
                       active, last_state, last_price, created_at
                FROM price_watches
                WHERE id = ?
                """,
                (watch_id,),
            ).fetchone()
        return dict(row) if row else {"id": watch_id}

    def list_price_watches(self, active_only: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            if active_only:
                rows = self._conn.execute(
                    """
                    SELECT id, market, reference, direction, threshold, label,
                           active, last_state, last_price, created_at
                    FROM price_watches
                    WHERE active = 1
                    ORDER BY id DESC
                    """
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, market, reference, direction, threshold, label,
                           active, last_state, last_price, created_at
                    FROM price_watches
                    ORDER BY id DESC
                    """
                ).fetchall()
        return [dict(row) for row in rows]

    def delete_price_watch(self, watch_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM price_watches WHERE id = ?", (watch_id,))
            self._conn.commit()

    def update_price_watch_state(self, watch_id: int, state: str, price: float | None) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE price_watches
                SET last_state = ?, last_price = ?
                WHERE id = ?
                """,
                (state, price, watch_id),
            )
            self._conn.commit()

    def create_triggered_alert(
        self,
        kind: str,
        title: str,
        body: str,
        url: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = payload or {}
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO triggered_alerts(kind, title, body, url, payload_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (kind, title, body, url, json.dumps(payload, ensure_ascii=True)),
            )
            self._conn.commit()
            row = self._conn.execute(
                """
                SELECT id, kind, title, body, url, payload_json, seen, created_at
                FROM triggered_alerts
                WHERE id = ?
                """,
                (int(cur.lastrowid),),
            ).fetchone()
        return self._row_to_alert(row) if row else {}

    def list_triggered_alerts(self, unseen_only: bool = False, limit: int = 200) -> list[dict[str, Any]]:
        with self._lock:
            if unseen_only:
                rows = self._conn.execute(
                    """
                    SELECT id, kind, title, body, url, payload_json, seen, created_at
                    FROM triggered_alerts
                    WHERE seen = 0
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT id, kind, title, body, url, payload_json, seen, created_at
                    FROM triggered_alerts
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [self._row_to_alert(row) for row in rows]

    def mark_alert_seen(self, alert_id: int) -> None:
        with self._lock:
            self._conn.execute("UPDATE triggered_alerts SET seen = 1 WHERE id = ?", (alert_id,))
            self._conn.commit()

    def get_state(self, key: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM source_state WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set_state(self, key: str, value: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO source_state(key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (key, value, now),
            )
            self._conn.commit()

    def update_connector_status(
        self,
        source: str,
        success: bool,
        count: int = 0,
        error: str | None = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        with self._lock:
            if success:
                self._conn.execute(
                    """
                    INSERT INTO connector_status(source, last_success_at, last_count)
                    VALUES (?, ?, ?)
                    ON CONFLICT(source) DO UPDATE SET
                        last_success_at = excluded.last_success_at,
                        last_count = excluded.last_count,
                        last_error = NULL
                    """,
                    (source, now, count),
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO connector_status(source, last_error_at, last_error)
                    VALUES (?, ?, ?)
                    ON CONFLICT(source) DO UPDATE SET
                        last_error_at = excluded.last_error_at,
                        last_error = excluded.last_error
                    """,
                    (source, now, error or "Unknown error"),
                )
            self._conn.commit()

    def get_connector_status(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT source, last_success_at, last_error_at, last_error, last_count
                FROM connector_status
                ORDER BY source ASC
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def _row_to_item(self, row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        metadata_raw = payload.pop("metadata_json", "{}")
        try:
            payload["metadata"] = json.loads(metadata_raw) if metadata_raw else {}
        except json.JSONDecodeError:
            payload["metadata"] = {}
        payload["bookmarked"] = bool(payload.get("bookmarked"))
        return payload

    def _row_to_alert(self, row: sqlite3.Row) -> dict[str, Any]:
        payload = dict(row)
        raw = payload.pop("payload_json", "{}")
        try:
            payload["payload"] = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload["payload"] = {}
        payload["seen"] = bool(payload.get("seen"))
        return payload
