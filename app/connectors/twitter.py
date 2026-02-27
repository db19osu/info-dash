from __future__ import annotations

from pathlib import Path

from ..db import Database
from ..models import NormalizedItem
from ..settings import TwitterConfig
from ..utils import compact_text, parse_maybe_datetime


class TwitterConnector:
    def __init__(self, db: Database, config: TwitterConfig) -> None:
        self.db = db
        self.config = config
        self._client = None
        self._twikit_error: str | None = None

    async def close(self) -> None:
        return None

    async def fetch_new(self) -> list[NormalizedItem]:
        if not self.config.enabled or not self.config.list_ids:
            return []

        client = await self._ensure_client()
        if client is None:
            return []

        items: list[NormalizedItem] = []
        for list_id in self.config.list_ids:
            state_key = f"twitter:list:{list_id}"
            previous_state = self.db.get_state(state_key)
            previous_id = int(previous_state) if previous_state else None

            tweets = await client.get_list_tweets(list_id=list_id, count=30)
            if not tweets:
                continue

            max_id = 0
            fresh: list[NormalizedItem] = []
            for tweet in tweets:
                try:
                    tweet_id_int = int(tweet.id)
                except Exception:
                    continue

                max_id = max(max_id, tweet_id_int)
                if previous_id is not None and tweet_id_int <= previous_id:
                    continue

                user = getattr(tweet, "user", None)
                screen_name = getattr(user, "screen_name", None)
                author = f"@{screen_name}" if screen_name else "X User"
                text = getattr(tweet, "full_text", None) or getattr(tweet, "text", "")
                created = parse_maybe_datetime(getattr(tweet, "created_at", None))
                if created is None:
                    continue

                if screen_name:
                    url = f"https://x.com/{screen_name}/status/{tweet.id}"
                else:
                    url = f"https://x.com/i/status/{tweet.id}"

                fresh.append(
                    NormalizedItem(
                        source="twitter",
                        external_id=str(tweet.id),
                        author=author,
                        title=None,
                        text=compact_text(text),
                        url=url,
                        created_at=created,
                        metadata={
                            "list_id": list_id,
                            "favorite_count": getattr(tweet, "favorite_count", None),
                            "retweet_count": getattr(tweet, "retweet_count", None),
                            "view_count": getattr(tweet, "view_count", None),
                        },
                    )
                )

            if previous_id is None:
                if max_id:
                    self.db.set_state(state_key, str(max_id))
                continue

            if max_id and (previous_id is None or max_id > previous_id):
                self.db.set_state(state_key, str(max_id))

            items.extend(fresh)

        return sorted(items, key=lambda i: i.normalized_created_at())

    async def _ensure_client(self):
        if self._client is not None:
            return self._client

        try:
            from twikit import Client
        except Exception as exc:
            self._twikit_error = f"twikit import failed: {exc}"
            raise RuntimeError(self._twikit_error) from exc

        username = self.config.username or self.config.email
        password = self.config.password
        if not username or not password:
            raise RuntimeError(
                "Twitter credentials missing. Set TWITTER_USERNAME (or TWITTER_EMAIL) and TWITTER_PASSWORD."
            )

        cookies_path = Path(self.config.cookies_path)
        cookies_path.parent.mkdir(parents=True, exist_ok=True)

        client = Client(language="en-US")
        await client.login(
            auth_info_1=username,
            auth_info_2=self.config.email,
            password=password,
            cookies_file=str(cookies_path),
            enable_ui_metrics=False,
        )
        self._client = client
        return self._client
