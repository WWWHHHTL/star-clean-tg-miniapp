"""Схемы запросов/ответов API и доменные функции (цены, телефоны, слоты)."""
from __future__ import annotations

import math
import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------- статусы

STATUS_NEW = "new"
STATUS_ACCEPTED = "accepted"
STATUS_REJECTED = "rejected"
STATUS_DONE = "done"
STATUS_CANCELLED = "cancelled"

# Статусы, которые занимают время в расписании
ACTIVE_STATUSES = (STATUS_NEW, STATUS_ACCEPTED, STATUS_DONE)

STATUS_LABELS = {
    STATUS_NEW: "🆕 новый",
    STATUS_ACCEPTED: "✅ принят",
    STATUS_REJECTED: "❌ отклонён",
    STATUS_DONE: "🏁 выполнен",
    STATUS_CANCELLED: "🚫 отменён",
}

FIELD_TITLES = {
    "idempotency_key": "Ключ заказа",
    "items": "Услуги",
    "date": "Дата",
    "time": "Время",
    "name": "Имя",
    "phone": "Телефон",
    "address": "Адрес",
    "comment": "Комментарий",
    "consent": "Согласие на обработку данных",
    "hours": "Длительность",
    "object_type": "Что убираем",
    "promo_code": "Промокод",
    "area": "Площадь",
}

MONTHS_GEN = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]
WEEKDAYS_SHORT = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]

# ---------------------------------------------------------------- форматирование


def format_money(value: int) -> str:
    """3000 -> '3 000' (неразрывный пробел)."""
    return f"{int(value):,}".replace(",", " ")


def price_label(price: int, fixed: bool) -> str:
    return f"{format_money(price)} ₽" if fixed else f"от {format_money(price)} ₽"


def normalize_phone(raw: str) -> str | None:
    """Возвращает '+7XXXXXXXXXX' или None, если номер не российский/неполный."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        digits = "7" + digits
    if len(digits) == 11 and digits[0] == "8":
        digits = "7" + digits[1:]
    if len(digits) != 11 or digits[0] != "7":
        return None
    return "+" + digits


def format_phone(phone: str) -> str:
    """'+79991234567' -> '+7 (999) 123-45-67'."""
    d = re.sub(r"\D", "", phone)
    if len(d) != 11:
        return phone
    return f"+7 ({d[1:4]}) {d[4:7]}-{d[7:9]}-{d[9:11]}"


def format_date_human(value: str | date) -> str:
    """'2026-11-16' -> 'пн, 16 ноября'."""
    d = date.fromisoformat(value) if isinstance(value, str) else value
    return f"{WEEKDAYS_SHORT[d.weekday()]}, {d.day} {MONTHS_GEN[d.month - 1]}"


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n) % 100
    if 11 <= n <= 19:
        return many
    n %= 10
    if n == 1:
        return one
    if 2 <= n <= 4:
        return few
    return many


# ---------------------------------------------------------------- слоты


def hours_needed(duration_min: int) -> int:
    """Сколько часовых слотов подряд занимает заказ (минимум 1)."""
    return max(1, math.ceil(max(0, duration_min) / 60))


def build_occupancy(booked: list[tuple[int, int]]) -> list[int]:
    """booked: [(час начала, длительность в часах)] -> занятость по 24 часам."""
    occ = [0] * 24
    for start, hours in booked:
        for h in range(start, min(24, start + hours)):
            occ[h] += 1
    return occ


def slot_is_free(occ: list[int], start: int, hours: int, crews: int, work_end: int) -> bool:
    if start + hours > work_end:
        return False
    return all(occ[h] < crews for h in range(start, start + hours))


def compute_slots(
    occ: list[int],
    hours: int,
    crews: int,
    first: int,
    last: int,
    work_end: int,
    earliest: datetime | None,
    day: date,
    tz,
) -> list[dict]:
    """Список слотов дня с признаком доступности и количеством свободных бригад."""
    result = []
    for h in range(first, last + 1):
        start_dt = datetime(day.year, day.month, day.day, h, tzinfo=tz)
        too_early = earliest is not None and start_dt < earliest
        free = (not too_early) and slot_is_free(occ, h, hours, crews, work_end)
        left = 0
        if free:
            left = min(crews - occ[x] for x in range(h, h + hours))
        result.append({"time": f"{h:02d}:00", "free": free, "left": left})
    return result


# ---------------------------------------------------------------- схемы API


class ServiceOut(BaseModel):
    id: int
    code: str
    title: str
    price: int
    fixed: bool
    price_label: str
    duration_min: float
    category: str
    is_main: bool
    max_qty: int
    min_qty: int
    unit: str
    icon: str


class OrderItemIn(BaseModel):
    service_id: int = Field(ge=1)
    qty: int = Field(default=1)  # для уборки — площадь в м²

    @field_validator("qty")
    @classmethod
    def _qty(cls, v: int) -> int:
        if v < 1 or v > 1000:
            raise ValueError("Количество должно быть от 1 до 1000")
        return v


def _check_items(v: list[OrderItemIn]) -> list[OrderItemIn]:
    if not v:
        raise ValueError("Выберите вид уборки")
    if len(v) > 30:
        raise ValueError("Слишком много позиций в заказе")
    return v


class QuoteIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    items: list[OrderItemIn]
    date: str | None = None
    object_type: str = "flat"
    promo_code: str = Field(default="", max_length=32)

    @field_validator("items")
    @classmethod
    def _items(cls, v: list[OrderItemIn]) -> list[OrderItemIn]:
        return _check_items(v)


class OrderIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    idempotency_key: str
    items: list[OrderItemIn]
    date: str
    time: str
    object_type: str = "flat"
    promo_code: str = Field(default="", max_length=32)
    name: str = ""
    phone: str = ""
    address: str = ""
    comment: str = ""
    consent: bool = False

    @field_validator("idempotency_key")
    @classmethod
    def _key(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", v or ""):
            raise ValueError("Некорректный ключ заказа — обновите страницу и попробуйте снова")
        return v

    @field_validator("items")
    @classmethod
    def _items(cls, v: list[OrderItemIn]) -> list[OrderItemIn]:
        return _check_items(v)

    @field_validator("object_type")
    @classmethod
    def _object_type(cls, v: str) -> str:
        if v not in ("flat", "office", "cottage"):
            raise ValueError("Выберите, что убираем: квартира, офис или коттедж")
        return v

    @field_validator("date")
    @classmethod
    def _date(cls, v: str) -> str:
        try:
            date.fromisoformat(v)
        except (TypeError, ValueError):
            raise ValueError("Выберите дату уборки") from None
        return v

    @field_validator("time")
    @classmethod
    def _time(cls, v: str) -> str:
        if not re.fullmatch(r"([01]\d|2[0-3]):00", v or ""):
            raise ValueError("Выберите время уборки")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = re.sub(r"\s+", " ", v or "").strip()
        if not v:
            raise ValueError("Укажите имя")
        if len(v) < 2 or len(v) > 60:
            raise ValueError("Имя должно быть от 2 до 60 символов")
        return v

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        if not (v or "").strip():
            raise ValueError("Укажите телефон")
        phone = normalize_phone(v)
        if not phone:
            raise ValueError("Телефон должен быть в формате +7 (XXX) XXX-XX-XX")
        return phone

    @field_validator("address")
    @classmethod
    def _address(cls, v: str) -> str:
        v = re.sub(r"\s+", " ", v or "").strip()
        if not v:
            raise ValueError("Укажите адрес")
        if len(v) < 5:
            raise ValueError("Адрес слишком короткий — укажите улицу, дом и квартиру")
        if len(v) > 300:
            raise ValueError("Адрес слишком длинный (до 300 символов)")
        return v

    @field_validator("comment")
    @classmethod
    def _comment(cls, v: str) -> str:
        v = (v or "").strip()
        if len(v) > 1000:
            raise ValueError("Комментарий слишком длинный (до 1000 символов)")
        return v

    @field_validator("consent")
    @classmethod
    def _consent(cls, v: bool) -> bool:
        if not v:
            raise ValueError("Нужно согласие на обработку персональных данных")
        return v


class SiteOrderIn(OrderIn):
    """Заявка с сайта. website — скрытое поле-ловушка: человек его не видит и не заполняет."""

    website: str = Field(default="", max_length=200)
