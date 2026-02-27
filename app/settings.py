from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv


def _as_bool(value: object, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _as_int(value: object, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass(slots=True)
class SubstackFeedConfig:
    name: str
    url: str


@dataclass(slots=True)
class SubstackConfig:
    enabled: bool = True
    feeds: list[SubstackFeedConfig] = field(default_factory=list)
    home_feed_endpoint: str | None = None


@dataclass(slots=True)
class TwitterConfig:
    enabled: bool = True
    list_ids: list[str] = field(default_factory=list)
    cookies_path: Path = Path(".secrets/twitter_cookies.json")
    username: str | None = None
    email: str | None = None
    password: str | None = None


@dataclass(slots=True)
class TelegramConfig:
    enabled: bool = True
    groups: list[str] = field(default_factory=list)
    watched_usernames: list[str] = field(default_factory=list)
    api_id: int | None = None
    api_hash: str | None = None
    session_name: Path = Path(".secrets/telegram")


@dataclass(slots=True)
class AppSettings:
    root: Path
    db_path: Path
    poll_interval_seconds: int
    market_poll_interval_seconds: int
    host: str
    port: int
    substack: SubstackConfig
    twitter: TwitterConfig
    telegram: TelegramConfig
    bootstrap_keywords: list[str]
    substack_session_cookie: str | None = None



def _load_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Expected mapping at {path}")
    return raw


def load_settings(root: Path | None = None) -> AppSettings:
    project_root = (root or Path(__file__).resolve().parent.parent).resolve()
    load_dotenv(project_root / ".env")

    config_path = project_root / "config" / "sources.yaml"
    cfg = _load_yaml(config_path)

    poll_interval_seconds = _as_int(cfg.get("poll_interval_seconds"), 45)
    market_poll_interval_seconds = _as_int(cfg.get("market_poll_interval_seconds"), 20)

    sources_cfg = cfg.get("sources") or {}
    substack_cfg = sources_cfg.get("substack") or {}
    twitter_cfg = sources_cfg.get("twitter") or {}
    telegram_cfg = sources_cfg.get("telegram") or {}

    substack_feeds: list[SubstackFeedConfig] = []
    for raw_feed in substack_cfg.get("feeds", []):
        if not isinstance(raw_feed, dict):
            continue
        name = str(raw_feed.get("name") or "Unnamed Feed").strip()
        url = str(raw_feed.get("url") or "").strip()
        if not url:
            continue
        substack_feeds.append(SubstackFeedConfig(name=name, url=url))

    substack = SubstackConfig(
        enabled=_as_bool(substack_cfg.get("enabled"), True),
        feeds=substack_feeds,
        home_feed_endpoint=(str(substack_cfg.get("home_feed_endpoint")).strip() if substack_cfg.get("home_feed_endpoint") else None),
    )

    twitter = TwitterConfig(
        enabled=_as_bool(twitter_cfg.get("enabled"), True),
        list_ids=[str(value).strip() for value in twitter_cfg.get("list_ids", []) if str(value).strip()],
        cookies_path=project_root / str(twitter_cfg.get("cookies_path") or ".secrets/twitter_cookies.json"),
        username=(os.getenv("TWITTER_USERNAME") or str(twitter_cfg.get("username") or "").strip() or None),
        email=(os.getenv("TWITTER_EMAIL") or str(twitter_cfg.get("email") or "").strip() or None),
        password=(os.getenv("TWITTER_PASSWORD") or None),
    )

    telegram_api_id = os.getenv("TELEGRAM_API_ID") or telegram_cfg.get("api_id")
    telegram = TelegramConfig(
        enabled=_as_bool(telegram_cfg.get("enabled"), True),
        groups=[str(value).strip() for value in telegram_cfg.get("groups", []) if str(value).strip()],
        watched_usernames=[
            str(value).strip().lstrip("@").lower()
            for value in telegram_cfg.get("watched_usernames", [])
            if str(value).strip()
        ],
        api_id=_as_int(telegram_api_id, 0) or None,
        api_hash=(os.getenv("TELEGRAM_API_HASH") or str(telegram_cfg.get("api_hash") or "").strip() or None),
        session_name=project_root / str(os.getenv("TELEGRAM_SESSION_NAME") or telegram_cfg.get("session_name") or ".secrets/telegram"),
    )

    bootstrap_keywords = [
        str(value).strip() for value in (cfg.get("alerts", {}) or {}).get("keywords", []) if str(value).strip()
    ]

    db_path = project_root / str(cfg.get("db_path") or "data/dashboard.db")

    return AppSettings(
        root=project_root,
        db_path=db_path,
        poll_interval_seconds=poll_interval_seconds,
        market_poll_interval_seconds=market_poll_interval_seconds,
        host=str(os.getenv("APP_HOST") or cfg.get("host") or "127.0.0.1"),
        port=_as_int(os.getenv("APP_PORT") or cfg.get("port"), 8080),
        substack=substack,
        twitter=twitter,
        telegram=telegram,
        bootstrap_keywords=bootstrap_keywords,
        substack_session_cookie=(os.getenv("SUBSTACK_SESSION_COOKIE") or os.getenv("SUBSTACK_SID") or None),
    )
