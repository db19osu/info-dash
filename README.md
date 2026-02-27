# Singular Info Dashboard

Local-first dashboard that merges:
- Substack creator posts
- X (Twitter) list timelines
- Telegram messages from selected users inside selected groups
- Optional Dexscreener + TradingView-style price alerts

No AI summarization, no deduplication, and read-only stream with bookmarks.

## What ships in v1

- Unified stream with source tabs (All/Substack/X/Telegram)
- Bookmarks side rail
- Keyword alerts (source-specific or global)
- Price alerts:
  - `dexscreener` uses Dexscreener token API
  - `tradingview` uses Binance symbol price checks (for TV-style crypto tickers)
- Chart launcher opens Dexscreener + TradingView in parallel popups
- First run primes cursors and only starts collecting new items after startup

## Quick start

1. Create a virtualenv and install dependencies.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Configure environment variables.

```bash
cp .env.example .env
```

3. Configure sources.

```bash
cp config/sources.example.yaml config/sources.yaml
# edit config/sources.yaml
```

4. Bootstrap auth sessions.

```bash
python scripts/login_telegram.py
python scripts/login_twitter.py
```

5. Run.

```bash
python run.py
```

Open: `http://127.0.0.1:8080`

## Config reference

`config/sources.yaml`

```yaml
poll_interval_seconds: 45
market_poll_interval_seconds: 20
sources:
  substack:
    enabled: true
    feeds:
      - name: Creator Name
        url: https://creator.substack.com/feed
    # optional:
    # home_feed_endpoint: https://substack.com/api/v1/homefeed
  twitter:
    enabled: true
    cookies_path: .secrets/twitter_cookies.json
    list_ids: ["123", "456"]
  telegram:
    enabled: true
    session_name: .secrets/telegram
    groups: ["group username or exact dialog title"]
    watched_usernames: ["xheme", "frankdegods"]
alerts:
  keywords: ["keyword1", "keyword2"]
```

## Notes and constraints

- Substack:
  - Best path is adding feed URLs for creators.
  - For paid/private content, use a private feed URL or set `SUBSTACK_SESSION_COOKIE`.
  - Optional `home_feed_endpoint` is unofficial and may break if Substack changes internals.
- X lists:
  - Uses `twikit` (unofficial). Credentials/cookies are local only.
- Telegram:
  - Uses your user account session via Telethon.
  - Message links are generated for direct jump back to the group message.
- Price alerts:
  - `tradingview` market mode currently expects Binance-compatible symbols (example: `BINANCE:BTCUSDT` or `BTCUSDT`).

## API endpoints

- `GET /api/timeline`
- `GET /api/bookmarks`
- `POST /api/bookmarks`
- `DELETE /api/bookmarks/{item_id}`
- `GET /api/keyword-alerts`
- `POST /api/keyword-alerts`
- `DELETE /api/keyword-alerts/{id}`
- `GET /api/price-watches`
- `POST /api/price-watches`
- `DELETE /api/price-watches/{id}`
- `GET /api/alerts`
- `POST /api/alerts/{id}/seen`
- `GET /api/status`

## Troubleshooting

- If Telegram says unauthorized: run `python scripts/login_telegram.py` again.
- If X ingestion fails: refresh cookies via `python scripts/login_twitter.py`.
- If Substack items do not appear: validate feed URLs manually in browser.
