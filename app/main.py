"""Точка входа: FastAPI (API + статика мини-аппа) и aiogram-бот в одном процессе.

Запуск:  python -m app.main
"""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import uvicorn
from aiogram import Bot
from aiogram.types import Update
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

from .api import ApiError, api_error_handler, router as api_router, unhandled_error_handler, validation_error_handler
from .bot import create_bot, create_dispatcher, setup_bot_ui
from .config import ConfigError, Settings
from .db import Database

STATIC_DIR = Path(__file__).parent / "static"
log = logging.getLogger("starclean")


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


class NoCacheStatic(StaticFiles):
    """index.html всегда свежий; css/js кешируются по версии в query (?v=)."""

    async def get_response(self, path: str, scope) -> Response:
        response = await super().get_response(path, scope)
        if response.headers.get("content-type", "").startswith(("text/html", "application/json")):
            response.headers["Cache-Control"] = "no-cache"
        else:
            response.headers.setdefault("Cache-Control", "public, max-age=3600")
        return response


def create_app(settings: Settings | None = None, bot: Any = None) -> FastAPI:
    settings = settings or Settings.from_env()
    db = Database(settings.db_path)
    if bot is None and settings.bot_mode != "off":
        bot = create_bot(settings)
    dp = create_dispatcher(settings, db)
    real_bot = isinstance(bot, Bot)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await db.connect()
        await db.migrate()
        polling_task: asyncio.Task | None = None

        if real_bot and settings.bot_mode in ("webhook", "polling"):
            me = await bot.get_me()
            app.state.bot_username = me.username or ""
            log.info("Бот @%s запущен в режиме %s", me.username, settings.bot_mode)
            await setup_bot_ui(bot, settings)
            if settings.bot_mode == "webhook":
                await bot.set_webhook(
                    url=settings.webhook_url,
                    secret_token=settings.webhook_secret,
                    allowed_updates=dp.resolve_used_update_types(),
                    drop_pending_updates=False,
                )
                log.info("Webhook установлен: %s", settings.webhook_url)
            else:
                await bot.delete_webhook(drop_pending_updates=False)
                polling_task = asyncio.create_task(
                    dp.start_polling(bot, handle_signals=False, close_bot_session=False)
                )
        log.info("Сайт: %s, мини-приложение: %s", settings.webapp_url, settings.miniapp_url)
        try:
            yield
        finally:
            if polling_task is not None:
                with contextlib.suppress(Exception):
                    await dp.stop_polling()
                polling_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await polling_task
            if real_bot:
                await bot.session.close()
            await db.close()
            log.info("Остановлено")

    app = FastAPI(
        title="Star Clean API",
        lifespan=lifespan,
        docs_url="/api/docs" if settings.dev_mode else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if settings.dev_mode else None,
    )
    app.state.settings = settings
    app.state.db = db
    app.state.bot = bot
    app.state.dp = dp
    app.state.bot_username = ""  # заполняется при запуске бота — для кнопки «Заказать в Telegram» на сайте

    app.add_exception_handler(ApiError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)
    app.include_router(api_router)

    @app.get("/health", include_in_schema=False)
    async def health() -> dict:
        return {"ok": True}

    if settings.bot_mode == "webhook":

        @app.post(settings.webhook_path, include_in_schema=False)
        async def telegram_webhook(request: Request) -> dict:
            token = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
            if not hmac.compare_digest(token, settings.webhook_secret):
                raise HTTPException(status_code=403, detail="forbidden")
            try:
                update = Update.model_validate(await request.json(), context={"bot": bot})
                await dp.feed_update(bot, update)
            except Exception:  # noqa: BLE001 — Telegram не должен ретраить апдейт бесконечно
                log.exception("Ошибка обработки webhook-апдейта")
            return {"ok": True}

    app.mount("/", NoCacheStatic(directory=STATIC_DIR, html=True), name="static")
    return app


def run() -> None:
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        setup_logging()
        log.error("Ошибка настройки: %s", exc)
        sys.exit(2)
    setup_logging(settings.log_level)
    uvicorn.run(
        create_app(settings),
        host=settings.host,
        port=settings.port,
        log_config=None,
        proxy_headers=True,
        forwarded_allow_ips="*",
    )


if __name__ == "__main__":
    run()
