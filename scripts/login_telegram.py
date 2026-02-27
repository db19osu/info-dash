from __future__ import annotations

import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv


async def main() -> None:
    load_dotenv()

    try:
        from telethon import TelegramClient
    except Exception as exc:
        raise RuntimeError(f"telethon is required: {exc}") from exc

    api_id_raw = os.getenv("TELEGRAM_API_ID")
    api_hash = os.getenv("TELEGRAM_API_HASH")
    session_name = Path(os.getenv("TELEGRAM_SESSION_NAME") or ".secrets/telegram")

    if not api_id_raw or not api_hash:
        raise RuntimeError("Set TELEGRAM_API_ID and TELEGRAM_API_HASH in .env")

    api_id = int(api_id_raw)
    session_name.parent.mkdir(parents=True, exist_ok=True)

    client = TelegramClient(str(session_name), api_id, api_hash)
    await client.start()
    print(f"Telegram session saved at {session_name}")
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
