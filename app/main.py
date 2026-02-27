from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from .alert_engine import AlertEngine
from .connectors.substack import SubstackConnector
from .connectors.telegram import TelegramConnector
from .connectors.twitter import TwitterConnector
from .db import Database
from .markets import MarketClient
from .poller import PollManager
from .settings import load_settings


class BookmarkIn(BaseModel):
    item_id: int


class KeywordAlertIn(BaseModel):
    keyword: str = Field(min_length=1, max_length=120)
    source_filter: str | None = Field(default=None)


class PriceWatchIn(BaseModel):
    market: str = Field(min_length=1, max_length=50)
    reference: str = Field(min_length=1, max_length=150)
    direction: str = Field(min_length=1, max_length=10)
    threshold: float
    label: str | None = Field(default=None, max_length=120)


ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Jinja2Templates(directory=str(ROOT / "app" / "templates"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings(ROOT)
    db = Database(settings.db_path)
    db.init_schema()

    for keyword in settings.bootstrap_keywords:
        try:
            db.add_keyword_alert(keyword, None)
        except Exception:
            continue

    market_client = MarketClient()
    alert_engine = AlertEngine(db, market_client)

    substack = SubstackConnector(db, settings.substack, settings.substack_session_cookie)
    twitter = TwitterConnector(db, settings.twitter)
    telegram = TelegramConnector(db, settings.telegram)

    poller = PollManager(
        db=db,
        substack=substack,
        twitter=twitter,
        telegram=telegram,
        alert_engine=alert_engine,
        poll_interval_seconds=settings.poll_interval_seconds,
        market_poll_interval_seconds=settings.market_poll_interval_seconds,
    )

    app.state.settings = settings
    app.state.db = db
    app.state.poller = poller
    app.state.market_client = market_client

    await poller.start()
    yield

    await poller.stop()
    db.close()


app = FastAPI(title="Singular Info Dashboard", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(ROOT / "app" / "static")), name="static")


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    settings = request.app.state.settings
    return TEMPLATES.TemplateResponse(
        "index.html",
        {
            "request": request,
            "poll_interval_seconds": settings.poll_interval_seconds,
            "market_poll_interval_seconds": settings.market_poll_interval_seconds,
        },
    )


@app.get("/api/timeline")
def api_timeline(
    request: Request,
    source: str = Query(default="all"),
    limit: int = Query(default=300, ge=1, le=1000),
):
    db: Database = request.app.state.db
    return {"items": db.get_timeline(source=source, limit=limit)}


@app.get("/api/bookmarks")
def api_bookmarks(request: Request):
    db: Database = request.app.state.db
    return {"items": db.get_bookmarks()}


@app.post("/api/bookmarks")
def api_add_bookmark(request: Request, payload: BookmarkIn):
    db: Database = request.app.state.db
    db.add_bookmark(payload.item_id)
    return {"ok": True}


@app.delete("/api/bookmarks/{item_id}")
def api_delete_bookmark(request: Request, item_id: int):
    db: Database = request.app.state.db
    db.remove_bookmark(item_id)
    return {"ok": True}


@app.get("/api/keyword-alerts")
def api_keyword_alerts(request: Request):
    db: Database = request.app.state.db
    return {"alerts": db.list_keyword_alerts()}


@app.post("/api/keyword-alerts")
def api_add_keyword_alert(request: Request, payload: KeywordAlertIn):
    db: Database = request.app.state.db
    source_filter = (payload.source_filter or "").strip().lower() or None
    if source_filter and source_filter not in {"substack", "twitter", "telegram"}:
        raise HTTPException(status_code=400, detail="source_filter must be one of substack/twitter/telegram")
    alert = db.add_keyword_alert(payload.keyword, source_filter)
    return {"alert": alert}


@app.delete("/api/keyword-alerts/{alert_id}")
def api_delete_keyword_alert(request: Request, alert_id: int):
    db: Database = request.app.state.db
    db.delete_keyword_alert(alert_id)
    return {"ok": True}


@app.get("/api/price-watches")
def api_price_watches(request: Request):
    db: Database = request.app.state.db
    return {"watches": db.list_price_watches()}


@app.post("/api/price-watches")
def api_add_price_watch(request: Request, payload: PriceWatchIn):
    db: Database = request.app.state.db

    market = payload.market.strip().lower()
    direction = payload.direction.strip().lower()
    if market not in {"dexscreener", "tradingview"}:
        raise HTTPException(status_code=400, detail="market must be dexscreener or tradingview")
    if direction not in {"above", "below"}:
        raise HTTPException(status_code=400, detail="direction must be above or below")

    watch = db.add_price_watch(
        market=market,
        reference=payload.reference.strip(),
        direction=direction,
        threshold=float(payload.threshold),
        label=(payload.label.strip() if payload.label else None),
    )
    return {"watch": watch}


@app.delete("/api/price-watches/{watch_id}")
def api_delete_price_watch(request: Request, watch_id: int):
    db: Database = request.app.state.db
    db.delete_price_watch(watch_id)
    return {"ok": True}


@app.get("/api/alerts")
def api_alerts(
    request: Request,
    unseen_only: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=1000),
):
    db: Database = request.app.state.db
    return {"alerts": db.list_triggered_alerts(unseen_only=unseen_only, limit=limit)}


@app.post("/api/alerts/{alert_id}/seen")
def api_alert_seen(request: Request, alert_id: int):
    db: Database = request.app.state.db
    db.mark_alert_seen(alert_id)
    return {"ok": True}


@app.get("/api/status")
def api_status(request: Request):
    db: Database = request.app.state.db
    settings = request.app.state.settings
    return {
        "connectors": db.get_connector_status(),
        "poll_interval_seconds": settings.poll_interval_seconds,
        "market_poll_interval_seconds": settings.market_poll_interval_seconds,
        "source_config": {
            "substack_feeds": [feed.name for feed in settings.substack.feeds],
            "twitter_lists": settings.twitter.list_ids,
            "telegram_groups": settings.telegram.groups,
            "telegram_watched": settings.telegram.watched_usernames,
        },
    }
