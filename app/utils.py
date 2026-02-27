from __future__ import annotations

import email.utils
from datetime import datetime, timezone
from typing import Any


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def parse_maybe_datetime(value: Any) -> datetime | None:
    if value is None:
        return None

    if isinstance(value, datetime):
        return ensure_utc(value)

    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)

    if isinstance(value, str):
        v = value.strip()
        if not v:
            return None

        # Handles X timestamps like "Mon Jan 01 00:00:00 +0000 2024".
        try:
            parsed_email = email.utils.parsedate_to_datetime(v)
            if parsed_email is not None:
                return ensure_utc(parsed_email)
        except Exception:
            pass

        if v.endswith("Z"):
            v = v[:-1] + "+00:00"

        for candidate in (v, v.split(".")[0] + "+00:00" if "." in v and "+" not in v else None):
            if not candidate:
                continue
            try:
                return ensure_utc(datetime.fromisoformat(candidate))
            except Exception:
                continue

    return None


def compact_text(value: str, max_chars: int = 400) -> str:
    clean = " ".join(value.split())
    if len(clean) <= max_chars:
        return clean
    return clean[: max_chars - 1] + "…"
