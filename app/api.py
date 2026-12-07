"""HTTP API для мини-приложения и сайта."""
from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import date, datetime, timedelta
from typing import Any

from aiogram.utils.web_app import safe_parse_webapp_init_data
from fastapi import APIRouter, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .bot import client_created_text, notify_client, send_owner_card
from .config import Settings
from .db import Database, IdempotencyConflictError, RateLimitError, SlotTakenError
from .models import (
    FIELD_TITLES,
    OrderIn,
    OrderItemIn,
    QuoteIn,
    ServiceOut,
    SiteOrderIn,
    build_occupancy,
    compute_slots,
    price_label,
)
from .promos import (
    OBJECT_TYPES,
    Quote,
    QuoteError,
    build_quote,
    new_year,
    promo_active,
    promo_cards,
    service_price_label,
)

log = logging.getLogger("starclean.api")

INIT_DATA_MAX_AGE = timedelta(hours=24)

router = APIRouter(prefix="/api")


class ApiError(Exception):
    def __init__(self, status: int, message: str, fields: dict[str, str] | None = None, code: str = "error"):
        super().__init__(message)
        self.status = status
        self.message = message
        self.fields = fields or {}
        self.code = code


# ====================================================================== обработчики ошибок


async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content={"ok": False, "code": exc.code, "error": exc.message, "fields": exc.fields},
    )


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    fields: dict[str, str] = {}
    for err in exc.errors():
        loc = [str(x) for x in err.get("loc", ()) if x not in ("body", "query")]
        field = loc[0] if loc else "request"
        if field in fields:
            continue
        msg = str(err.get("msg", ""))
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, "):]
        elif err.get("type") == "missing":
            msg = f"Заполните поле «{FIELD_TITLES.get(field, field)}»"
        elif err.get("type") == "json_invalid":
            msg = "Некорректный формат запроса"
        else:
            msg = f"Поле «{FIELD_TITLES.get(field, field)}» заполнено неверно"
        fields[field] = msg
    first = next(iter(fields.values()), "Проверьте данные заказа")
    return JSONResponse(
        status_code=422,
        content={"ok": False, "code": "validation", "error": first, "fields": fields},
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    log.exception("Необработанная ошибка %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"ok": False, "code": "server", "error": "Внутренняя ошибка сервера. Попробуйте ещё раз чуть позже."},
    )


# ====================================================================== зависимости


def _ctx(request: Request) -> tuple[Settings, Database, Any]:
    st = request.app.state
    return st.settings, st.db, st.bot


def authenticate(request: Request, settings: Settings) -> dict:
    """Проверяет подпись Telegram initData и возвращает пользователя."""
    init_data = request.headers.get("X-Telegram-Init-Data", "")
    if not init_data:
        if settings.dev_mode:
            return {"id": settings.owner_chat_id or 1, "username": "dev", "first_name": "Dev"}
        raise ApiError(401, "Откройте приложение через Telegram-бота Star Clean", code="auth")
    try:
        data = safe_parse_webapp_init_data(token=settings.bot_token, init_data=init_data)
    except ValueError:
        raise ApiError(401, "Сессия Telegram недействительна. Закройте и откройте приложение заново", code="auth")
    auth_date = data.auth_date
    if auth_date.tzinfo is None:
        auth_date = auth_date.replace(tzinfo=datetime.now().astimezone().tzinfo)
    if datetime.now(auth_date.tzinfo) - auth_date > INIT_DATA_MAX_AGE:
        raise ApiError(401, "Сессия устарела. Закройте и откройте приложение заново", code="auth")
    if data.user is None:
        raise ApiError(401, "Не удалось определить пользователя Telegram", code="auth")
    return {"id": data.user.id, "username": data.user.username, "first_name": data.user.first_name}


def _now(settings: Settings) -> datetime:
    return datetime.now(settings.tz)


def _allowed_day(settings: Settings, raw: str) -> date:
    try:
        day = date.fromisoformat(raw)
    except ValueError:
        raise ApiError(400, "Некорректная дата", {"date": "Выберите дату уборки"}, code="date")
    today = _now(settings).date()
    if day < today or day >= today + timedelta(days=settings.days_ahead):
        raise ApiError(
            400,
            f"Можно выбрать дату на ближайшие {settings.days_ahead} дней",
            {"date": "Выберите дату из календаря"},
            code="date",
        )
    return day


def _earliest_start(settings: Settings) -> datetime:
    return _now(settings) + timedelta(hours=settings.lead_hours)


def _day_cap(settings: Settings) -> int:
    """Сколько часов в рабочем дне можно занять одним заказом."""
    return settings.work_end_hour - settings.slot_first_hour


def _optional_user(request: Request, settings: Settings) -> dict | None:
    try:
        return authenticate(request, settings)
    except ApiError:
        return None


async def _quote(
    settings: Settings,
    db: Database,
    items: list[OrderItemIn],
    *,
    clean_date: date | None,
    history: dict[str, int] | None,
    promo_code: str,
) -> Quote:
    qty_by_id: dict[int, int] = {}
    for item in items:
        qty_by_id[item.service_id] = qty_by_id.get(item.service_id, 0) + item.qty
    services = {s["id"]: s for s in await db.list_services()}  # только активные
    try:
        return build_quote(
            settings,
            services,
            qty_by_id,
            today=_now(settings).date(),
            clean_date=clean_date,
            history=history,
            promo_code=promo_code,
        )
    except QuoteError as exc:
        raise ApiError(400, exc.message, {exc.field: exc.message}, code="items") from None


def _free_dates_before_new_year(settings: Settings, booked_by_day: dict[str, list[tuple[int, int]]]) -> int | None:
    """Сколько дат до 31 декабря (в пределах записи) ещё имеют свободное время. None — не показываем."""
    today = _now(settings).date()
    ny = new_year(settings)
    if ny is None or not promo_active(settings, today) or today >= ny:
        return None
    last = min(ny - timedelta(days=1), today + timedelta(days=settings.days_ahead - 1))
    count, day = 0, today
    earliest = _earliest_start(settings)
    while day <= last:
        occ = build_occupancy(booked_by_day.get(day.isoformat(), []))
        slots = compute_slots(
            occ, 1, settings.crews, settings.slot_first_hour, settings.slot_last_hour,
            settings.work_end_hour, earliest, day, settings.tz,
        )
        if any(s["free"] for s in slots):
            count += 1
        day += timedelta(days=1)
    return count


# ====================================================================== эндпоинты


@router.get("/config")
async def get_config(request: Request) -> dict:
    settings, _, _ = _ctx(request)
    now = _now(settings)
    last_start_today = now.replace(hour=settings.slot_last_hour, minute=0, second=0, microsecond=0)
    return {
        "today_open": _earliest_start(settings) <= last_start_today,
        "manager": settings.manager_username,
        "manager_link": settings.manager_link,
        "bot_username": getattr(request.app.state, "bot_username", "") or "",
        "city": settings.city,
        "today": now.date().isoformat(),
        "days_ahead": settings.days_ahead,
        "slot_first_hour": settings.slot_first_hour,
        "slot_last_hour": settings.slot_last_hour,
        "work_end_hour": settings.work_end_hour,
        "lead_hours": settings.lead_hours,
        "day_hours": _day_cap(settings),
        "min_order": settings.min_order,
        "object_types": OBJECT_TYPES,
        "promo_active": promo_active(settings, now.date()),
        "dev_mode": settings.dev_mode,
    }


@router.get("/services", response_model=list[ServiceOut])
async def get_services(request: Request) -> list[dict]:
    _, db, _ = _ctx(request)
    services = await db.list_services()
    return [{**s, "price_label": service_price_label(s)} for s in services]


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


# Сайт не знает клиента до отправки заявки: показываем цену как для нового клиента
# (со скидкой на первую уборку), а при оформлении проверяем историю по телефону.
SITE_ASSUMED_HISTORY = {"active": 0, "confirmed": 0}


@router.post("/quote")
async def post_quote(request: Request, payload: QuoteIn) -> dict:
    """Предварительный расчёт: скидки, подарок, длительность. Заказ не создаётся."""
    settings, db, _ = _ctx(request)
    user = _optional_user(request, settings)
    history = await db.user_history(int(user["id"])) if user else None
    quote = await _quote(
        settings, db, payload.items,
        clean_date=_parse_date(payload.date), history=history, promo_code=payload.promo_code,
    )
    return {"ok": True, **quote.as_dict()}


@router.post("/site/quote")
async def post_site_quote(request: Request, payload: QuoteIn) -> dict:
    """Расчёт для сайта: как для нового клиента."""
    settings, db, _ = _ctx(request)
    quote = await _quote(
        settings, db, payload.items,
        clean_date=_parse_date(payload.date), history=SITE_ASSUMED_HISTORY, promo_code=payload.promo_code,
    )
    return {"ok": True, **quote.as_dict()}


@router.get("/promos")
async def get_promos(request: Request) -> dict:
    """Акции для вкладки «Акции» и честный счётчик свободных дат до Нового года."""
    settings, db, _ = _ctx(request)
    user = _optional_user(request, settings)
    history = await db.user_history(int(user["id"])) if user else None
    today = _now(settings).date()
    booked: dict[str, list[tuple[int, int]]] = {}
    for i in range(settings.days_ahead):
        day = (today + timedelta(days=i)).isoformat()
        booked[day] = await db.booked_for_day(day)
    return {
        "promos": promo_cards(settings, today, history),
        "free_dates_before_new_year": _free_dates_before_new_year(settings, booked),
    }


@router.get("/slots")
async def get_slots(
    request: Request,
    date_: str = Query(alias="date", description="YYYY-MM-DD"),
    hours: int = Query(default=1, ge=1, le=72),
) -> dict:
    settings, db, _ = _ctx(request)
    day = _allowed_day(settings, date_)
    occ = build_occupancy(await db.booked_for_day(day.isoformat()))
    big_job = hours > _day_cap(settings)
    hours = min(hours, _day_cap(settings))  # большой объём занимает бригаду на весь день
    slots = compute_slots(
        occ,
        hours,
        settings.crews,
        settings.slot_first_hour,
        settings.slot_last_hour,
        settings.work_end_hour,
        _earliest_start(settings),
        day,
        settings.tz,
    )
    return {"date": day.isoformat(), "hours": hours, "big_job": big_job, "slots": slots}


def _client_ip_hash(request: Request, settings: Settings) -> str | None:
    """IP клиента храним только в виде хеша с секретом — для антиспама, не дольше суток."""
    ip = request.client.host if request.client else ""
    if not ip:
        return None
    salt = (settings.webhook_secret or settings.bot_token or "starclean").encode()
    return hmac.new(salt, ip.encode(), hashlib.sha256).hexdigest()[:32]


async def _place_order(
    request: Request,
    payload: OrderIn,
    *,
    user_id: int,
    username: str | None,
    history: dict[str, int],
    source: str,
    ip_hash: str | None = None,
) -> dict:
    """Общее оформление для мини-приложения и сайта: расчёт, проверки времени, запись, уведомления."""
    settings, db, bot = _ctx(request)

    # ---- дата и расчёт на сервере (цены, скидки, подарок — из базы, а не от клиента)
    day = _allowed_day(settings, payload.date)
    quote = await _quote(
        settings, db, payload.items, clean_date=day, history=history, promo_code=payload.promo_code
    )
    if payload.promo_code and quote.code_error:
        raise ApiError(400, quote.code_error, {"promo_code": quote.code_error}, code="promo_code")
    hours = quote.occ_hours

    # ---- время
    start_hour = int(payload.time[:2])
    if not (settings.slot_first_hour <= start_hour <= settings.slot_last_hour):
        raise ApiError(400, "Это время недоступно", {"time": "Выберите время из списка"}, code="time")
    start_dt = datetime(day.year, day.month, day.day, start_hour, tzinfo=settings.tz)
    if start_dt < _earliest_start(settings):
        raise ApiError(
            400,
            f"Ближайшее время для заказа — не раньше чем через {settings.lead_hours} ч",
            {"time": "Выберите более позднее время"},
            code="time",
        )
    if start_hour + hours > settings.work_end_hour:
        raise ApiError(
            400,
            f"Уборка займёт ≈{hours} ч и не успеет закончиться до {settings.work_end_hour}:00 — выберите время раньше",
            {"time": "Выберите время раньше"},
            code="time",
        )

    data = {
        "user_id": user_id,
        "username": username,
        "source": source,
        "ip_hash": ip_hash,
        "items": quote.items,
        "total": quote.total,
        "base_total": quote.base_total,
        "discount": quote.discount,
        "promo": quote.promo,
        "big_job": quote.big_job,
        "object_type": payload.object_type,
        "has_from": quote.has_from,
        "duration_min": quote.duration_min,
        "hours": hours,
        "clean_date": day.isoformat(),
        "clean_time": payload.time,
        "start_hour": start_hour,
        "name": payload.name,
        "phone": payload.phone,
        "address": payload.address,
        "comment": payload.comment,
        "idempotency_key": payload.idempotency_key,
    }

    try:
        order, duplicate = await db.create_order(
            data,
            crews=settings.crews,
            work_end=settings.work_end_hour,
            max_per_day=settings.max_orders_per_day,
            max_per_phone=settings.site_orders_per_phone,
        )
    except SlotTakenError:
        raise ApiError(
            409, "Это время только что заняли — выберите другое, пожалуйста", {"time": "Время занято"}, code="slot_taken"
        )
    except RateLimitError as exc:
        if exc.kind == "phone":
            msg = f"С этого номера уже оставлено {settings.site_orders_per_phone} заявки за сутки — мы вам перезвоним"
        elif exc.kind == "ip":
            msg = "Слишком много заявок с этого устройства. Попробуйте завтра"
        else:
            msg = f"С одного аккаунта можно оформить не больше {settings.max_orders_per_day} заказов в сутки. " + (
                f"Напишите менеджеру @{settings.manager_username}" if settings.manager_username else "Попробуйте завтра"
            )
        raise ApiError(429, msg, code="rate_limit")
    except IdempotencyConflictError:
        raise ApiError(409, "Повторите отправку заказа", code="idempotency")

    if duplicate:
        log.info("Повторная отправка заказа №%s (ключ %s) — дубль не создан", order["id"], payload.idempotency_key)
        if not order.get("owner_message_id") and bot is not None:
            await send_owner_card(bot, settings, db, order)  # прошлая отправка владельцу не удалась
    else:
        log.info(
            "Новый заказ №%s (%s): user=%s, %s %s, %s ч, от %s ₽ (скидка %s ₽)",
            order["id"], source, order["user_id"], order["clean_date"], order["clean_time"], quote.hours,
            quote.total, quote.discount,
        )
        if bot is not None:
            await send_owner_card(bot, settings, db, order)
            await notify_client(bot, order, client_created_text(order, settings))

    return {
        "ok": True,
        "order_id": order["id"],
        "duplicate": duplicate,
        "total": order["total"],
        "base_total": order["base_total"],
        "discount": order["discount"],
        "promo": order["promo"],
        "total_label": price_label(order["total"], not order["has_from"]),
        "date": order["clean_date"],
        "time": order["clean_time"],
        "manager": settings.manager_username,
    }


@router.post("/order")
async def create_order(request: Request, payload: OrderIn) -> dict:
    settings, db, _ = _ctx(request)
    user = authenticate(request, settings)
    user_id = int(user["id"])
    return await _place_order(
        request, payload,
        user_id=user_id, username=user.get("username"), history=await db.user_history(user_id), source="tg",
    )


@router.post("/site/order")
async def create_site_order(request: Request, payload: SiteOrderIn) -> dict:
    """Заявка с сайта: без Telegram. Антиспам — лимиты по телефону и IP плюс скрытое поле-ловушка."""
    settings, db, _ = _ctx(request)
    if payload.website:
        # Поле заполнил робот. Отвечаем «успехом», чтобы он не подбирал обход, но заявку не создаём
        log.info("Заявка с сайта отброшена: заполнено поле-ловушка")
        return {"ok": True, "order_id": 0, "duplicate": False, "total": 0, "base_total": 0, "discount": 0,
                "promo": [], "total_label": "", "date": payload.date, "time": payload.time, "manager": ""}
    return await _place_order(
        request, payload,
        user_id=0, username=None, history=await db.phone_history(payload.phone), source="site",
        ip_hash=_client_ip_hash(request, settings),
    )
