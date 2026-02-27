from __future__ import annotations

import asyncio
import getpass
import os
from pathlib import Path

from dotenv import load_dotenv


async def main() -> None:
    load_dotenv()

    try:
        from twikit import Client
    except Exception as exc:
        raise RuntimeError(f"twikit is required: {exc}") from exc

    username = (os.getenv("TWITTER_USERNAME") or "").strip()
    email = (os.getenv("TWITTER_EMAIL") or "").strip() or None
    password = os.getenv("TWITTER_PASSWORD")

    if not username:
        username = input("TWITTER username/email: ").strip()
    if not password:
        password = getpass.getpass("TWITTER password: ")

    if not username or not password:
        raise RuntimeError("Username/email and password are required.")

    cookies_path = Path(os.getenv("TWITTER_COOKIES_PATH") or ".secrets/twitter_cookies.json")
    cookies_path.parent.mkdir(parents=True, exist_ok=True)

    client = Client(language="en-US")
    await client.login(
        auth_info_1=username,
        auth_info_2=email,
        password=password,
        cookies_file=str(cookies_path),
        enable_ui_metrics=False,
    )

    print(f"Saved cookies to {cookies_path}")


if __name__ == "__main__":
    asyncio.run(main())
