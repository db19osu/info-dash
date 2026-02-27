from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from ..db import Database
from ..models import NormalizedItem
from ..settings import TelegramConfig
from ..utils import compact_text


class TelegramConnector:
    def __init__(self, db: Database, config: TelegramConfig) -> None:
        self.db = db
        self.config = config
        self._client = None
        self._entity_cache: dict[str, Any] = {}

    async def close(self) -> None:
        if self._client is not None:
            await self._client.disconnect()

    async def fetch_new(self) -> list[NormalizedItem]:
        if not self.config.enabled:
            return []
        if not self.config.groups or not self.config.watched_usernames:
            return []

        client = await self._ensure_client()
        watched = {name.lower().lstrip("@") for name in self.config.watched_usernames}

        all_items: list[NormalizedItem] = []
        for group_ref in self.config.groups:
            entity = await self._resolve_entity(group_ref)
            if entity is None:
                continue

            state_key = f"telegram:chat:{self._entity_id(entity)}"
            previous_state = self.db.get_state(state_key)
            previous_id = int(previous_state) if previous_state else None

            messages = await client.get_messages(entity, limit=80)
            if not messages:
                continue

            max_message_id = 0
            sender_cache: dict[int, Any] = {}
            fresh: list[NormalizedItem] = []

            for message in messages:
                if not getattr(message, "id", None):
                    continue
                max_message_id = max(max_message_id, int(message.id))

                if previous_id is not None and int(message.id) <= previous_id:
                    continue

                text = getattr(message, "message", None)
                if not text:
                    continue

                sender = None
                sender_id = getattr(message, "sender_id", None)
                if sender_id is not None:
                    sender = sender_cache.get(int(sender_id))
                    if sender is None:
                        sender = await message.get_sender()
                        sender_cache[int(sender_id)] = sender
                else:
                    sender = await message.get_sender()

                username = (getattr(sender, "username", None) or "").lower().lstrip("@")
                if username not in watched:
                    continue

                author = f"@{username}" if username else self._display_name(sender)
                created_at = getattr(message, "date", None) or datetime.now(timezone.utc)
                url = self._message_url(entity, int(message.id))

                fresh.append(
                    NormalizedItem(
                        source="telegram",
                        external_id=f"{self._entity_id(entity)}:{message.id}",
                        author=author,
                        title=self._entity_name(entity),
                        text=compact_text(text, max_chars=1000),
                        url=url,
                        created_at=created_at,
                        metadata={
                            "chat_id": self._entity_id(entity),
                            "chat_name": self._entity_name(entity),
                            "message_id": int(message.id),
                            "sender_id": getattr(sender, "id", None),
                        },
                    )
                )

            if previous_id is None:
                if max_message_id:
                    self.db.set_state(state_key, str(max_message_id))
                continue

            if max_message_id and (previous_id is None or max_message_id > previous_id):
                self.db.set_state(state_key, str(max_message_id))

            all_items.extend(fresh)

        return sorted(all_items, key=lambda i: i.normalized_created_at())

    async def _ensure_client(self):
        if self._client is not None:
            return self._client

        if not self.config.api_id or not self.config.api_hash:
            raise RuntimeError("Telegram credentials missing. Set TELEGRAM_API_ID and TELEGRAM_API_HASH.")

        try:
            from telethon import TelegramClient
        except Exception as exc:
            raise RuntimeError(f"telethon import failed: {exc}") from exc

        self.config.session_name.parent.mkdir(parents=True, exist_ok=True)

        client = TelegramClient(str(self.config.session_name), self.config.api_id, self.config.api_hash)
        await client.connect()
        if not await client.is_user_authorized():
            await client.disconnect()
            raise RuntimeError(
                "Telegram session is not authorized. Run `python scripts/login_telegram.py` first."
            )

        self._client = client
        return self._client

    async def _resolve_entity(self, group_ref: str):
        key = group_ref.strip().lower()
        if key in self._entity_cache:
            return self._entity_cache[key]

        client = await self._ensure_client()

        entity = None
        try:
            entity = await client.get_entity(group_ref)
        except Exception:
            pass

        if entity is None:
            async for dialog in client.iter_dialogs():
                if dialog.name and dialog.name.strip().lower() == key:
                    entity = dialog.entity
                    break

        if entity is not None:
            self._entity_cache[key] = entity
        return entity

    def _entity_id(self, entity: Any) -> int:
        try:
            from telethon import utils as telethon_utils

            peer_id = telethon_utils.get_peer_id(entity)
            return int(peer_id)
        except Exception:
            return int(getattr(entity, "id", 0))

    def _entity_name(self, entity: Any) -> str:
        return str(getattr(entity, "title", None) or getattr(entity, "username", None) or "Telegram")

    def _display_name(self, sender: Any) -> str:
        if sender is None:
            return "Telegram User"
        username = getattr(sender, "username", None)
        if username:
            return f"@{username}"
        first = getattr(sender, "first_name", "") or ""
        last = getattr(sender, "last_name", "") or ""
        full = (first + " " + last).strip()
        return full or "Telegram User"

    def _message_url(self, entity: Any, message_id: int) -> str | None:
        username = getattr(entity, "username", None)
        if username:
            return f"https://t.me/{username}/{message_id}"

        peer_id = self._entity_id(entity)
        value = str(peer_id)
        if value.startswith("-100"):
            value = value[4:]
        elif value.startswith("-"):
            value = value[1:]

        if value and value != "0":
            return f"https://t.me/c/{value}/{message_id}"
        return None
