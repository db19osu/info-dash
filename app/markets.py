from __future__ import annotations

from urllib.parse import quote

import httpx


class MarketClient:
    def __init__(self) -> None:
        self._http = httpx.AsyncClient(timeout=15)

    async def close(self) -> None:
        await self._http.aclose()

    async def fetch_price(self, market: str, reference: str) -> float | None:
        market_name = market.strip().lower()
        ref = reference.strip()

        if market_name == "dexscreener":
            return await self._fetch_dexscreener_price(ref)

        if market_name == "tradingview":
            # TradingView does not provide a free public quote API.
            # We map to Binance symbols for realtime-ish crypto alerts.
            return await self._fetch_binance_price(ref)

        return None

    def to_dexscreener_url(self, reference: str) -> str:
        return f"https://dexscreener.com/search?q={quote(reference.strip())}"

    def to_tradingview_url(self, reference: str) -> str:
        return f"https://www.tradingview.com/chart/?symbol={quote(reference.strip())}"

    async def _fetch_dexscreener_price(self, reference: str) -> float | None:
        response = await self._http.get(f"https://api.dexscreener.com/latest/dex/tokens/{quote(reference)}")
        if response.status_code != 200:
            return None

        payload = response.json()
        pairs = payload.get("pairs") or []
        if not pairs:
            return None

        def liquidity_key(pair: dict) -> float:
            liquidity = pair.get("liquidity") or {}
            usd = liquidity.get("usd")
            try:
                return float(usd)
            except (TypeError, ValueError):
                return 0.0

        best_pair = sorted((p for p in pairs if isinstance(p, dict)), key=liquidity_key, reverse=True)[0]
        try:
            return float(best_pair.get("priceUsd"))
        except (TypeError, ValueError):
            return None

    async def _fetch_binance_price(self, reference: str) -> float | None:
        symbol = reference.strip().upper()
        if ":" in symbol:
            _, symbol = symbol.split(":", 1)

        response = await self._http.get("https://api.binance.com/api/v3/ticker/price", params={"symbol": symbol})
        if response.status_code != 200:
            return None

        payload = response.json()
        try:
            return float(payload.get("price"))
        except (TypeError, ValueError):
            return None
