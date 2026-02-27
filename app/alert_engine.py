from __future__ import annotations

from .db import Database
from .markets import MarketClient


class AlertEngine:
    def __init__(self, db: Database, market_client: MarketClient) -> None:
        self.db = db
        self.market_client = market_client

    def process_new_items(self, items: list[dict]) -> None:
        if not items:
            return

        rules = self.db.list_keyword_alerts()
        if not rules:
            return

        for item in items:
            source = (item.get("source") or "").lower()
            haystack = " ".join(
                [
                    str(item.get("author") or ""),
                    str(item.get("title") or ""),
                    str(item.get("text") or ""),
                ]
            ).lower()

            for rule in rules:
                keyword = (rule.get("keyword") or "").strip().lower()
                if not keyword:
                    continue
                source_filter = (rule.get("source_filter") or "").strip().lower()
                if source_filter and source_filter != source:
                    continue
                if keyword not in haystack:
                    continue

                self.db.create_triggered_alert(
                    kind="keyword",
                    title=f"Keyword match: {keyword}",
                    body=f"{item.get('author', 'Unknown')} in {source}: {item.get('text', '')}",
                    url=item.get("url"),
                    payload={
                        "item_id": item.get("id"),
                        "source": source,
                        "keyword": keyword,
                    },
                )

    async def check_price_watches(self) -> int:
        watches = self.db.list_price_watches(active_only=True)
        triggered_count = 0

        for watch in watches:
            market = str(watch.get("market") or "")
            reference = str(watch.get("reference") or "")
            direction = str(watch.get("direction") or "").lower()
            threshold = float(watch.get("threshold") or 0)
            watch_id = int(watch.get("id"))

            if direction not in {"above", "below"}:
                continue

            try:
                price = await self.market_client.fetch_price(market, reference)
            except Exception:
                continue
            if price is None:
                continue

            met = price >= threshold if direction == "above" else price <= threshold
            new_state = "met" if met else "not_met"
            previous_state = str(watch.get("last_state") or "unknown")

            self.db.update_price_watch_state(watch_id, new_state, price)

            if met and previous_state != "met":
                label = watch.get("label") or f"{market}:{reference}"
                self.db.create_triggered_alert(
                    kind="price",
                    title=f"Price alert: {label}",
                    body=(
                        f"{reference} is {price:.6f}, crossing {direction} {threshold:.6f}"
                    ),
                    url=(
                        self.market_client.to_dexscreener_url(reference)
                        if market == "dexscreener"
                        else self.market_client.to_tradingview_url(reference)
                    ),
                    payload={
                        "watch_id": watch_id,
                        "market": market,
                        "reference": reference,
                        "price": price,
                        "direction": direction,
                        "threshold": threshold,
                    },
                )
                triggered_count += 1

        return triggered_count
