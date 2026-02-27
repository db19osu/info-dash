from __future__ import annotations

import asyncio
import logging

from .alert_engine import AlertEngine
from .connectors.substack import SubstackConnector
from .connectors.telegram import TelegramConnector
from .connectors.twitter import TwitterConnector
from .db import Database

logger = logging.getLogger(__name__)


class PollManager:
    def __init__(
        self,
        db: Database,
        substack: SubstackConnector,
        twitter: TwitterConnector,
        telegram: TelegramConnector,
        alert_engine: AlertEngine,
        poll_interval_seconds: int,
        market_poll_interval_seconds: int,
    ) -> None:
        self.db = db
        self.substack = substack
        self.twitter = twitter
        self.telegram = telegram
        self.alert_engine = alert_engine
        self.poll_interval_seconds = max(10, poll_interval_seconds)
        self.market_poll_interval_seconds = max(10, market_poll_interval_seconds)

        self._stop = asyncio.Event()
        self._ingest_task: asyncio.Task | None = None
        self._market_task: asyncio.Task | None = None

    async def start(self) -> None:
        self._stop.clear()

        # Run one immediate pass to prime cursors and start collecting quickly.
        await self._run_ingestion_once()
        await self._run_market_once()

        self._ingest_task = asyncio.create_task(self._ingestion_loop(), name="ingestion-loop")
        self._market_task = asyncio.create_task(self._market_loop(), name="market-loop")

    async def stop(self) -> None:
        self._stop.set()
        tasks = [task for task in [self._ingest_task, self._market_task] if task is not None]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        await self.substack.close()
        await self.twitter.close()
        await self.telegram.close()
        await self.alert_engine.market_client.close()

    async def _ingestion_loop(self) -> None:
        while not self._stop.is_set():
            try:
                await self._run_ingestion_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("Ingestion loop error: %s", exc)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.poll_interval_seconds)
            except asyncio.TimeoutError:
                continue

    async def _market_loop(self) -> None:
        while not self._stop.is_set():
            try:
                await self._run_market_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("Market loop error: %s", exc)
                self.db.update_connector_status("market-alerts", success=False, error=str(exc))
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.market_poll_interval_seconds)
            except asyncio.TimeoutError:
                continue

    async def _run_ingestion_once(self) -> None:
        for source, connector in (
            ("substack", self.substack),
            ("twitter", self.twitter),
            ("telegram", self.telegram),
        ):
            try:
                items = await connector.fetch_new()
                inserted = self.db.insert_items(items)
                if inserted:
                    self.alert_engine.process_new_items(inserted)
                self.db.update_connector_status(source, success=True, count=len(inserted))
            except Exception as exc:
                logger.warning("%s connector failed: %s", source, exc)
                self.db.update_connector_status(source, success=False, error=str(exc))

    async def _run_market_once(self) -> None:
        count = await self.alert_engine.check_price_watches()
        self.db.update_connector_status("market-alerts", success=True, count=count)
