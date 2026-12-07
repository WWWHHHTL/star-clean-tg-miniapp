"""Расчёт стоимости заказа и предновогодние акции.

Одна функция build_quote() считает всё: позиции, длительность, скидку, подарок.
Её используют и предварительный расчёт (/api/quote), и оформление (/api/order),
поэтому цена в приложении и в карточке владельца всегда совпадают.

Правила акций:
- скидки не суммируются: из подходящих применяется самая выгодная для клиента;
- подарок (мойка окна при генеральной до Нового года) действует вместе со скидкой;
- все акции работают по PROMO_UNTIL включительно (пусто — акции выключены).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

from .config import Settings
from .models import format_money, hours_needed

OBJECT_TYPES = {"flat": "Квартира", "office": "Офис", "cottage": "Коттедж"}

# Промокоды: скидка % на одну услугу (код услуги из прайса)
PROMO_CODES: dict[str, dict] = {
    "REMONT15": {"pct": 15, "service": "renovation", "title": "Промокод REMONT15: −15% на уборку после ремонта"},
    "CHIST15": {"pct": 15, "service": "sofa", "title": "Промокод CHIST15: −15% на химчистку дивана"},
}
REPEAT_PCT = 15  # скидка на генеральную в январе для тех, кто уже заказывал
GIFT = {"code": "gift_window", "title": "Мытьё окна снаружи, 1 створка — подарок", "duration_min": 15}
MAIN_FOR_GIFT = "general_m2"


class QuoteError(Exception):
    """Заказ нельзя посчитать: понятное сообщение для клиента."""

    def __init__(self, message: str, field: str = "items"):
        super().__init__(message)
        self.message = message
        self.field = field


@dataclass
class Quote:
    items: list[dict]
    base_total: int
    discount: int
    total: int
    has_from: bool
    duration_min: int
    hours: int  # сколько часов реально длится работа
    occ_hours: int  # сколько часов занимаем в расписании (не больше рабочего дня)
    big_job: bool
    promo: list[dict] = field(default_factory=list)  # [{kind, title, amount}]
    code_error: str | None = None  # промокод не подошёл (заказ всё равно можно оформить без него)
    code_note: str | None = None  # промокод подошёл, но применили более выгодную скидку

    def as_dict(self) -> dict:
        return {
            "items": self.items,
            "base_total": self.base_total,
            "discount": self.discount,
            "total": self.total,
            "has_from": self.has_from,
            "duration_min": self.duration_min,
            "hours": self.hours,
            "occ_hours": self.occ_hours,
            "big_job": self.big_job,
            "promo": self.promo,
            "code_error": self.code_error,
            "code_note": self.code_note,
        }


# ---------------------------------------------------------------- сезон акций


def promo_until(settings: Settings) -> date | None:
    return date.fromisoformat(settings.promo_until) if settings.promo_until else None


def promo_active(settings: Settings, today: date) -> bool:
    until = promo_until(settings)
    return until is not None and today <= until


def new_year(settings: Settings) -> date | None:
    """1 января, вокруг которого идёт сезон акций."""
    until = promo_until(settings)
    if until is None:
        return None
    return date(until.year if until.month <= 6 else until.year + 1, 1, 1)


def unit_label(service: dict) -> str:
    return "м²" if service.get("unit") == "m2" else "шт."


def service_price_label(service: dict) -> str:
    price = format_money(service["price"])
    if service.get("unit") == "m2":
        return f"{price} ₽/м²"
    if service.get("category") == "windows":
        return f"от {price} ₽/створка"
    return f"{price} ₽" if service.get("fixed") else f"от {price} ₽"


# ---------------------------------------------------------------- расчёт


def build_quote(
    settings: Settings,
    services: dict[int, dict],
    qty_by_id: dict[int, int],
    *,
    today: date,
    clean_date: date | None,
    history: dict[str, int] | None,
    promo_code: str = "",
    enforce_min: bool = True,
) -> Quote:
    """services — активные услуги по id; qty_by_id — {id: площадь или количество}."""
    missing = [sid for sid in qty_by_id if sid not in services]
    if missing:
        raise QuoteError("Часть услуг больше недоступна — обновите прайс")

    mains = [sid for sid in qty_by_id if services[sid]["is_main"]]
    if not mains:
        raise QuoteError("Выберите вид уборки: поддерживающая, генеральная или после ремонта")
    if len(mains) > 1:
        raise QuoteError("Можно выбрать только один вид уборки")

    items: list[dict] = []
    duration = 0.0
    for sid, qty in qty_by_id.items():
        s = services[sid]
        unit = s.get("unit", "pcs")
        if qty < s.get("min_qty", 1) or qty > s["max_qty"]:
            if unit == "m2":
                raise QuoteError(f"Площадь — от {s.get('min_qty', 1)} до {s['max_qty']} м²", field="area")
            raise QuoteError(f"«{s['title']}»: от {s.get('min_qty', 1)} до {s['max_qty']} шт. в одном заказе")
        subtotal = int(s["price"]) * qty
        duration += float(s["duration_min"]) * qty
        items.append(
            {
                "service_id": sid,
                "code": s["code"],
                "title": s["title"],
                "qty": qty,
                "unit": unit,
                "price": int(s["price"]),
                "fixed": bool(s["fixed"]),
                "subtotal": subtotal,
                "main": bool(s["is_main"]),
                "sort": s["sort"],
            }
        )
    items.sort(key=lambda x: x.pop("sort"))
    base_total = sum(it["subtotal"] for it in items)
    has_from = any(not it["fixed"] for it in items)
    main = next(it for it in items if it["main"])

    if enforce_min and settings.min_order and base_total < settings.min_order:
        need = format_money(settings.min_order)
        raise QuoteError(f"Минимальный заказ — {need} ₽. Увеличьте площадь или добавьте услуги")

    # ---- акции
    active = promo_active(settings, today)
    ny = new_year(settings)
    candidates: list[dict] = []
    code_error = code_note = None
    code = (promo_code or "").strip().upper()

    if active and history is not None:
        if history["active"] == 0 and settings.first_order_discount > 0:
            pct = settings.first_order_discount
            candidates.append(
                {"kind": "first", "title": f"Скидка {pct}% на первую уборку", "amount": round(base_total * pct / 100)}
            )
        if (
            history["confirmed"] > 0
            and main["code"] == MAIN_FOR_GIFT
            and clean_date is not None
            and ny is not None
            and clean_date.year == ny.year
            and clean_date.month == 1
        ):
            candidates.append(
                {
                    "kind": "repeat",
                    "title": f"Скидка {REPEAT_PCT}% на генеральную в январе",
                    "amount": round(main["subtotal"] * REPEAT_PCT / 100),
                }
            )

    code_candidate = None
    if code:
        rule = PROMO_CODES.get(code)
        if rule is None:
            code_error = "Такого промокода нет"
        elif not active:
            code_error = "Срок действия промокода закончился"
        else:
            target = next((it for it in items if it["code"] == rule["service"]), None)
            if target is None:
                title = next((s["title"] for s in services.values() if s["code"] == rule["service"]), "услугу")
                code_error = f"Промокод действует на «{title}» — добавьте её в заказ"
            else:
                code_candidate = {
                    "kind": "code",
                    "code": code,
                    "title": rule["title"],
                    "amount": round(target["subtotal"] * rule["pct"] / 100),
                }
                candidates.append(code_candidate)

    promo: list[dict] = []
    discount = 0
    if candidates:
        best = max(candidates, key=lambda c: c["amount"])
        if best["amount"] > 0:
            promo.append(best)
            discount = best["amount"]
        if code_candidate is not None and best is not code_candidate:
            code_note = f"Скидки не суммируются — применили более выгодную: {best['title'].lower()}"

    if active and ny is not None and clean_date is not None and clean_date < ny and main["code"] == MAIN_FOR_GIFT:
        items.append(
            {
                "service_id": 0,
                "code": GIFT["code"],
                "title": GIFT["title"],
                "qty": 1,
                "unit": "pcs",
                "price": 0,
                "fixed": True,
                "subtotal": 0,
                "main": False,
                "gift": True,
            }
        )
        duration += GIFT["duration_min"]
        promo.append({"kind": "gift", "title": "Мытьё окна в подарок", "amount": 0})

    duration_min = math.ceil(duration)
    hours = hours_needed(duration_min)
    day_cap = settings.work_end_hour - settings.slot_first_hour
    return Quote(
        items=items,
        base_total=base_total,
        discount=discount,
        total=max(0, base_total - discount),
        has_from=has_from,
        duration_min=duration_min,
        hours=hours,
        occ_hours=min(hours, day_cap),
        big_job=hours > day_cap,
        promo=promo,
        code_error=code_error,
        code_note=code_note,
    )


# ---------------------------------------------------------------- вкладка «Акции»


def promo_cards(settings: Settings, today: date, history: dict[str, int] | None) -> list[dict]:
    """Список акций для вкладки «Акции». eligible: True/False/None (None — не знаем клиента)."""
    if not promo_active(settings, today):
        return []
    ny = new_year(settings)
    known = history is not None
    cards: list[dict] = []
    if settings.first_order_discount > 0:
        cards.append(
            {
                "id": "first",
                "occasion": "Первая уборка у нас",
                "title": f"Скидка {settings.first_order_discount}% на первую уборку",
                "note": "Для новых клиентов. Применится автоматически",
                "service": "support",
                "pct": settings.first_order_discount,
                "target": "all",
                "eligible": (history["active"] == 0) if known else None,
                "not_eligible": "У вас уже есть заказы — эта скидка для новых клиентов",
            }
        )
    if ny is not None and today < ny:
        cards.append(
            {
                "id": "gift",
                "occasion": "Генеральная к Новому году",
                "title": "Мытьё окна в подарок",
                "note": "1 створка снаружи бесплатно при генеральной уборке с датой до 31 декабря",
                "service": MAIN_FOR_GIFT,
                "pct": 0,
                "gift": True,
                "target": "main",
                "eligible": True,
            }
        )
    if ny is not None:
        cards.append(
            {
                "id": "repeat",
                "occasion": "Уже заказывали у нас",
                "title": f"−{REPEAT_PCT}% на генеральную в январе",
                "note": "Для тех, кто уже заказывал у нас. Дата уборки — с 1 по 31 января",
                "service": MAIN_FOR_GIFT,
                "pct": REPEAT_PCT,
                "target": "main",
                "eligible": (history["confirmed"] > 0) if known else None,
                "not_eligible": "Скидка для тех, у кого уже был подтверждённый заказ",
            }
        )
    for code, rule in PROMO_CODES.items():
        is_sofa = rule["service"] == "sofa"
        cards.append(
            {
                "id": code.lower(),
                "occasion": "Химчистка дивана" if is_sofa else "После ремонта",
                "title": f"Промокод −{rule['pct']}%" + (" на химчистку" if is_sofa else " на уборку после ремонта"),
                "note": "Введите промокод на шаге «Проверьте заказ»"
                + (". Химчистка заказывается вместе с уборкой" if is_sofa else ""),
                "service": rule["service"],
                "code": code,
                "pct": rule["pct"],
                "target": "service",
                "eligible": True,
            }
        )
    return cards
