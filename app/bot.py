"""Telegram-бот: приветствие с кнопкой WebApp, уведомления, команды владельца."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart, Filter
from aiogram.types import (
    BotCommand,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)

from .config import Settings
from .db import Database
from .models import (
    ACTIVE_STATUSES,
    STATUS_ACCEPTED,
    STATUS_CANCELLED,
    STATUS_DONE,
    STATUS_LABELS,
    STATUS_NEW,
    STATUS_REJECTED,
    format_date_human,
    format_money,
    format_phone,
    plural,
    price_label,
)

log = logging.getLogger("starclean.bot")

MAX_MESSAGE = 4000


# ====================================================================== форматирование


def format_duration(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    if h and m:
        return f"{h} ч {m} мин"
    if h:
        return f"{h} ч"
    return f"{m} мин"


def total_label(order: dict) -> str:
    return price_label(order["total"], fixed=not order["has_from"])


OBJECT_LABELS = {"flat": "🏠 Квартира", "office": "🏢 Офис", "cottage": "🏡 Коттедж"}


def items_lines(order: dict) -> list[str]:
    lines = []
    for it in order["items"]:
        if it.get("gift"):
            lines.append(f"• 🎁 {escape(it['title'])}")
            continue
        if it.get("unit") == "m2":
            qty = f", {it['qty']} м² × {format_money(it['price'])} ₽"
        else:
            qty = f" × {it['qty']}" if it.get("qty", 1) > 1 else ""
        lines.append(f"• {escape(it['title'])}{qty} — {price_label(it['subtotal'], it['fixed'])}")
    return lines


def discount_lines(order: dict) -> list[str]:
    """Строки «до скидки / скидка» — только если скидка была."""
    if not order.get("discount"):
        return []
    lines = [f"Без скидки: {price_label(order['base_total'], fixed=not order['has_from'])}"]
    for p in order.get("promo") or []:
        if p.get("amount"):
            lines.append(f"🎁 {escape(p['title'])}: −{format_money(p['amount'])} ₽")
    return lines


def time_range(order: dict) -> str:
    end = order["start_hour"] + order["hours"]
    return f"{order['clean_time']}–{end:02d}:00"


def format_order_card(order: dict, settings: Settings) -> str:
    created = datetime.fromisoformat(order["created_at"]).astimezone(settings.tz)
    object_type = order.get("object_type") or "flat"
    lines = [
        f"<b>Заказ №{order['id']}</b> · {STATUS_LABELS.get(order['status'], order['status'])}",
        f"📅 <b>{format_date_human(order['clean_date'])}, {time_range(order)}</b> "
        f"(≈ {format_duration(order['duration_min'])})",
    ]
    if order.get("big_job"):
        lines.append(
            f"⚠️ <b>Большой объём: ≈ {format_duration(order['duration_min'])}</b> — больше рабочего дня. "
            "Согласуйте с клиентом сроки (два дня или две бригады)"
        )
    lines += [
        "",
        OBJECT_LABELS.get(object_type, object_type),
        *items_lines(order),
        *discount_lines(order),
        f"<b>Итого: {total_label(order)}</b>",
    ]
    if object_type in ("office", "cottage"):
        lines.append("<i>Офис/коттедж: точную сумму назовите после уточнения</i>")
    lines += [
        "",
        f"👤 {escape(order['name'])}",
        f"📞 <code>{format_phone(order['phone'])}</code>",
        f"📍 {escape(order['address'])}",
    ]
    if order.get("comment"):
        lines.append(f"💬 {escape(order['comment'])}")
    tg_parts = []
    if order["user_id"] > 0:
        tg_parts.append(f'<a href="tg://user?id={order["user_id"]}">профиль</a>')
    if order.get("username"):
        tg_parts.append("@" + escape(order["username"]))
    if tg_parts:
        tg_parts.append(f"ID <code>{order['user_id']}</code>")
        lines.append("✈️ Telegram: " + " · ".join(tg_parts))
    lines.append(f"<i>Создан {created:%d.%m %H:%M}</i>")
    if order.get("status_by") and order["status"] != STATUS_NEW:
        lines.append(f"<i>{STATUS_LABELS.get(order['status'], '')}: {escape(order['status_by'])}</i>")
    return "\n".join(lines)


def owner_keyboard(
    order: dict, *, with_contact: bool = True, confirm_reject: bool = False
) -> InlineKeyboardMarkup | None:
    oid = order["id"]
    rows: list[list[InlineKeyboardButton]] = []
    if order["status"] == STATUS_NEW:
        if confirm_reject:
            rows.append(
                [
                    InlineKeyboardButton(text="Да, отклонить", callback_data=f"o:rej:{oid}"),
                    InlineKeyboardButton(text="Назад", callback_data=f"o:back:{oid}"),
                ]
            )
        else:
            rows.append(
                [
                    InlineKeyboardButton(text="✅ Принять", callback_data=f"o:acc:{oid}"),
                    InlineKeyboardButton(text="❌ Отклонить", callback_data=f"o:rejq:{oid}"),
                ]
            )
    elif order["status"] == STATUS_ACCEPTED:
        rows.append([InlineKeyboardButton(text="🏁 Выполнен", callback_data=f"o:done:{oid}")])
    if with_contact and order["user_id"] > 0:
        rows.append([InlineKeyboardButton(text="💬 Написать клиенту", url=f"tg://user?id={order['user_id']}")])
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def webapp_keyboard(settings: Settings, text: str = "🧽 Оформить заказ") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=text, web_app=WebAppInfo(url=settings.miniapp_url))]]
    )


def split_message(text: str, limit: int = MAX_MESSAGE) -> list[str]:
    chunks, current = [], ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > limit and current:
            chunks.append(current)
            current = ""
        current += line + "\n"
    if current.strip():
        chunks.append(current)
    return chunks or [text]


# ====================================================================== отправка


async def send_owner_card(bot: Any, settings: Settings, db: Database, order: dict) -> bool:
    """Отправляет карточку нового заказа владельцу. Ошибки логируются, заказ не теряется."""
    text = format_order_card(order, settings)
    try:
        try:
            msg = await bot.send_message(settings.owner_chat_id, text, reply_markup=owner_keyboard(order))
        except TelegramBadRequest as exc:
            # Например, BUTTON_USER_PRIVACY_RESTRICTED — клиент запретил ссылки на свой профиль
            log.warning("Карточка с кнопкой «Написать клиенту» не отправилась (%s), шлю без неё", exc)
            msg = await bot.send_message(
                settings.owner_chat_id, text, reply_markup=owner_keyboard(order, with_contact=False)
            )
    except TelegramAPIError:
        log.exception("Не удалось отправить заказ №%s владельцу (OWNER_CHAT_ID=%s). "
                      "Владелец должен написать боту /start", order["id"], settings.owner_chat_id)
        return False
    await db.set_owner_message(order["id"], settings.owner_chat_id, msg.message_id)
    log.info("Заказ №%s отправлен владельцу", order["id"])
    return True


async def refresh_owner_card(
    bot: Any, settings: Settings, order: dict, *, chat_id: int | None = None, message_id: int | None = None,
    confirm_reject: bool = False,
) -> None:
    chat_id = chat_id or order.get("owner_chat_id")
    message_id = message_id or order.get("owner_message_id")
    if not chat_id or not message_id:
        return
    text = format_order_card(order, settings)
    for with_contact in (True, False):
        try:
            await bot.edit_message_text(
                text=text,
                chat_id=chat_id,
                message_id=message_id,
                reply_markup=owner_keyboard(order, with_contact=with_contact, confirm_reject=confirm_reject),
            )
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in str(exc):
                return
            if with_contact:
                continue
            log.warning("Не удалось обновить карточку заказа №%s: %s", order["id"], exc)
        except TelegramAPIError as exc:
            log.warning("Не удалось обновить карточку заказа №%s: %s", order["id"], exc)
            return


async def notify_client(bot: Any, order: dict, text: str) -> bool:
    if order["user_id"] <= 0:
        return False
    try:
        await bot.send_message(order["user_id"], text)
        return True
    except TelegramAPIError as exc:
        # Клиент мог заблокировать бота или ни разу не нажимать /start
        log.warning("Не удалось написать клиенту %s по заказу №%s: %s", order["user_id"], order["id"], exc)
        return False


def client_created_text(order: dict, settings: Settings) -> str:
    return "\n".join(
        [
            f"✨ <b>Спасибо! Заказ №{order['id']} получен.</b>",
            "",
            f"📅 {format_date_human(order['clean_date'])}, {order['clean_time']}",
            *items_lines(order),
            *discount_lines(order),
            f"<b>Итого: {total_label(order)}</b>",
            "",
            "Точную стоимость подтвердит менеджер. Мы напишем, как только примем заказ.",
            *([f"Вопросы — @{escape(settings.manager_username)}"] if settings.manager_username else []),
        ]
    )


def client_status_text(order: dict, settings: Settings) -> str | None:
    when = f"{format_date_human(order['clean_date'])}, {order['clean_time']}"
    manager = f"@{escape(settings.manager_username)}" if settings.manager_username else ""
    status = order["status"]
    if status == STATUS_ACCEPTED:
        who = f"Менеджер {manager}" if manager else "Менеджер"
        return (
            f"✅ <b>Заказ №{order['id']} подтверждён.</b>\n"
            f"Ждите нас {when}. {who} свяжется с вами, чтобы уточнить детали и итоговую стоимость."
        )
    if status == STATUS_REJECTED:
        hint = f"Напишите {manager} — подберём другое время." if manager else "Выберите, пожалуйста, другое время в приложении."
        return f"😔 К сожалению, мы не сможем выполнить заказ №{order['id']} ({when}).\n{hint}"
    if status == STATUS_DONE:
        return f"🏁 Уборка по заказу №{order['id']} завершена. Спасибо, что выбрали Star Clean! ✨"
    if status == STATUS_CANCELLED:
        hint = f"Если это ошибка — напишите {manager}." if manager else "Если это ошибка — оформите заказ заново."
        return f"🚫 Заказ №{order['id']} ({when}) отменён. {hint}"
    return None


# ====================================================================== фильтры


class IsAdmin(Filter):
    async def __call__(self, event: Message | CallbackQuery, settings: Settings) -> bool:
        user = event.from_user
        return bool(user and user.id in settings.admins)


def actor_name(user) -> str:
    name = user.full_name or str(user.id)
    if user.username:
        name += f" (@{user.username})"
    return name


# ====================================================================== роутер

async def cmd_start(message: Message, settings: Settings) -> None:
    text = (
        "Здравствуйте! Это <b>Star Clean</b> — чистота, которая видна ✨\n\n"
        "Выберите услуги, удобные дату и время — оформление займёт пару минут. "
        f"Работаем по городу {escape(settings.city)}.\n\n"
        "Нажмите кнопку ниже 👇"
    )
    await message.answer(text, reply_markup=webapp_keyboard(settings))
    if message.from_user and message.from_user.id in settings.admins:
        await message.answer(ADMIN_HELP)


ADMIN_HELP = (
    "<b>Вы администратор Star Clean.</b>\n"
    "/orders — последние 20 заказов\n"
    "/today — заказы на сегодня\n"
    "/stats — статистика за 7 и 30 дней\n"
    "/cancel &lt;номер&gt; — отменить заказ\n"
    "/myid — показать ваш Telegram ID"
)


async def cmd_myid(message: Message) -> None:
    uid = message.from_user.id if message.from_user else "—"
    await message.answer(f"Ваш Telegram ID: <code>{uid}</code>\nID этого чата: <code>{message.chat.id}</code>")


async def cmd_help(message: Message) -> None:
    await message.answer(ADMIN_HELP)


def short_line(order: dict) -> str:
    d = order["clean_date"]
    return (
        f"<b>№{order['id']}</b> · {d[8:10]}.{d[5:7]} {order['clean_time']} · "
        f"{STATUS_LABELS.get(order['status'], order['status'])}\n"
        f"    {escape(order['name'])}, <code>{format_phone(order['phone'])}</code> · {total_label(order)}"
    )


async def cmd_orders(message: Message, db: Database) -> None:
    orders = await db.recent_orders(20)
    if not orders:
        await message.answer("Заказов пока нет.")
        return
    text = "<b>Последние заказы</b>\n\n" + "\n".join(short_line(o) for o in orders)
    for chunk in split_message(text):
        await message.answer(chunk)


async def cmd_today(message: Message, db: Database, settings: Settings) -> None:
    today = datetime.now(settings.tz).date()
    orders = await db.orders_for_day(today.isoformat())
    active = [o for o in orders if o["status"] in ACTIVE_STATUSES]
    inactive = len(orders) - len(active)
    head = f"<b>Сегодня, {format_date_human(today)}</b> — {len(active)} {plural(len(active), 'заказ', 'заказа', 'заказов')}"
    if not active:
        await message.answer(head + "\n\nНа сегодня уборок нет.")
        return
    blocks = []
    for o in active:
        names = ", ".join(
            f"{it['title']}"
            + (f" {it['qty']} м²" if it.get("unit") == "m2" else (f" ×{it['qty']}" if it["qty"] > 1 else ""))
            for it in o["items"]
        )
        if o.get("object_type") in ("office", "cottage"):
            names = OBJECT_LABELS[o["object_type"]][2:] + ": " + names
        blocks.append(
            f"<b>{time_range(o)}</b> · №{o['id']} · {STATUS_LABELS.get(o['status'])}\n"
            f"👤 {escape(o['name'])}, <code>{format_phone(o['phone'])}</code>\n"
            f"📍 {escape(o['address'])}\n"
            f"🧽 {escape(names)} — {total_label(o)}"
            + (f"\n💬 {escape(o['comment'])}" if o.get("comment") else "")
        )
    text = head + "\n\n" + "\n\n".join(blocks)
    if inactive:
        text += f"\n\n<i>Отклонено/отменено: {inactive}</i>"
    for chunk in split_message(text):
        await message.answer(chunk)


def _period_stats(orders: list[dict]) -> tuple[int, int, int]:
    active = [o for o in orders if o["status"] in ACTIVE_STATUSES]
    return len(orders), len(active), sum(o["total"] for o in active)


async def cmd_stats(message: Message, db: Database) -> None:
    now = datetime.now(timezone.utc)
    lines = ["<b>📊 Статистика</b>", ""]
    month_orders: list[dict] = []
    for days in (7, 30):
        orders = await db.orders_created_since(now - timedelta(days=days))
        if days == 30:
            month_orders = orders
        total, active, amount = _period_stats(orders)
        lines.append(
            f"<b>За {days} дней:</b> {total} {plural(total, 'заказ', 'заказа', 'заказов')}"
            f" (в работе/выполнено: {active}), сумма от {format_money(amount)} ₽"
        )
    counter: dict[str, int] = {}
    for o in month_orders:
        if o["status"] not in ACTIVE_STATUSES:
            continue
        for it in o["items"]:
            if it.get("gift"):
                continue
            counter[it["title"]] = counter.get(it["title"], 0) + 1  # в скольких заказах встречается
    lines.append("")
    if counter:
        lines.append("<b>Топ-3 услуги за 30 дней:</b>")
        top = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        for i, (title, n) in enumerate(top, 1):
            lines.append(f"{i}. {escape(title)} — в {n} {plural(n, 'заказе', 'заказах', 'заказах')}")
    else:
        lines.append("За 30 дней заказов с услугами нет.")
    lines.append("\n<i>Сумма — по ценам «от», без отклонённых и отменённых.</i>")
    await message.answer("\n".join(lines))


async def cmd_cancel(message: Message, command: CommandObject, db: Database, settings: Settings, bot: Bot) -> None:
    arg = (command.args or "").strip().lstrip("№#")
    if not arg.isdigit():
        await message.answer("Укажите номер заказа: <code>/cancel 12</code>")
        return
    order, err = await db.set_status(
        int(arg), STATUS_CANCELLED, (STATUS_NEW, STATUS_ACCEPTED), by=actor_name(message.from_user)
    )
    if err == "not_found":
        await message.answer(f"Заказ №{arg} не найден.")
        return
    if err == "bad_status":
        await message.answer(
            f"Заказ №{arg} нельзя отменить: он {STATUS_LABELS.get(order['status'], order['status'])}."
        )
        return
    await refresh_owner_card(bot, settings, order)
    sent = await notify_client(bot, order, client_status_text(order, settings))
    await message.answer(
        f"🚫 Заказ №{order['id']} отменён, время освобождено."
        + ("" if sent else "\n<i>Клиенту написать не удалось — свяжитесь с ним по телефону.</i>")
    )


# ---------------------------------------------------------------- кнопки под карточкой

TRANSITIONS = {
    "acc": (STATUS_ACCEPTED, (STATUS_NEW,)),
    "rej": (STATUS_REJECTED, (STATUS_NEW,)),
    "done": (STATUS_DONE, (STATUS_ACCEPTED,)),
}


async def on_order_button(callback: CallbackQuery, db: Database, settings: Settings, bot: Bot) -> None:
    try:
        _, action, raw_id = (callback.data or "").split(":")
        order_id = int(raw_id)
    except ValueError:
        await callback.answer("Некорректная кнопка", show_alert=True)
        return

    msg = callback.message
    chat_id = msg.chat.id if msg else None
    message_id = msg.message_id if msg else None

    if action in ("rejq", "back"):
        order = await db.get_order(order_id)
        if order is None:
            await callback.answer("Заказ не найден", show_alert=True)
            return
        await refresh_owner_card(
            bot, settings, order, chat_id=chat_id, message_id=message_id, confirm_reject=action == "rejq"
        )
        await callback.answer("Подтвердите отклонение" if action == "rejq" else None)
        return

    if action not in TRANSITIONS:
        await callback.answer("Неизвестное действие", show_alert=True)
        return

    new_status, allowed = TRANSITIONS[action]
    order, err = await db.set_status(order_id, new_status, allowed, by=actor_name(callback.from_user))
    if err == "not_found":
        await callback.answer("Заказ не найден", show_alert=True)
        return
    if err == "bad_status":
        await callback.answer(
            f"Статус уже изменён: {STATUS_LABELS.get(order['status'], order['status'])}", show_alert=True
        )
        await refresh_owner_card(bot, settings, order, chat_id=chat_id, message_id=message_id)
        return

    await refresh_owner_card(bot, settings, order, chat_id=chat_id, message_id=message_id)
    sent = await notify_client(bot, order, client_status_text(order, settings))
    label = STATUS_LABELS.get(order["status"], order["status"])
    await callback.answer(f"Заказ №{order_id}: {label}" + ("" if sent else ". Клиенту написать не удалось"))


async def on_order_button_denied(callback: CallbackQuery) -> None:
    await callback.answer("Нет доступа: управлять заказами может только администратор", show_alert=True)


async def on_contact(message: Message) -> None:
    """Номер, переданный из мини-аппа кнопкой «Взять из Telegram», — ничего не делаем."""
    return


async def fallback(message: Message, settings: Settings) -> None:
    text = "Чтобы оформить уборку, нажмите кнопку ниже."
    if settings.manager_username:
        text += f" Если есть вопрос — напишите менеджеру @{escape(settings.manager_username)}."
    await message.answer(
        text,
        reply_markup=webapp_keyboard(settings),
    )


# ====================================================================== фабрики


def create_bot(settings: Settings) -> Bot:
    return Bot(token=settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


def build_router() -> Router:
    """Новый роутер на каждый Dispatcher (роутер aiogram нельзя подключить дважды)."""
    r = Router(name="starclean")
    r.message.register(cmd_start, CommandStart())
    r.message.register(cmd_myid, Command("myid"))
    r.message.register(cmd_help, Command("help"), IsAdmin())
    r.message.register(cmd_orders, Command("orders"), IsAdmin())
    r.message.register(cmd_today, Command("today"), IsAdmin())
    r.message.register(cmd_stats, Command("stats"), IsAdmin())
    r.message.register(cmd_cancel, Command("cancel"), IsAdmin())
    r.callback_query.register(on_order_button, F.data.startswith("o:"), IsAdmin())
    r.callback_query.register(on_order_button_denied, F.data.startswith("o:"))
    r.message.register(on_contact, F.contact)
    r.message.register(fallback, F.chat.type == "private")
    return r


def create_dispatcher(settings: Settings, db: Database) -> Dispatcher:
    dp = Dispatcher()
    dp["settings"] = settings
    dp["db"] = db
    dp.include_router(build_router())

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        log.exception("Ошибка при обработке апдейта: %s", event.exception, exc_info=event.exception)
        return True

    return dp


async def setup_bot_ui(bot: Bot, settings: Settings) -> None:
    """Команды и кнопка меню WebApp. Ошибки не критичны — только логируем."""
    try:
        await bot.set_my_commands(
            [BotCommand(command="start", description="Оформить заказ на уборку")],
            scope=BotCommandScopeDefault(),
        )
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="Заказать", web_app=WebAppInfo(url=settings.miniapp_url))
        )
    except TelegramAPIError as exc:
        log.warning("Не удалось настроить меню бота: %s", exc)

    admin_commands = [
        BotCommand(command="orders", description="Последние 20 заказов"),
        BotCommand(command="today", description="Заказы на сегодня"),
        BotCommand(command="stats", description="Статистика за 7/30 дней"),
        BotCommand(command="cancel", description="Отменить заказ: /cancel 12"),
        BotCommand(command="start", description="Открыть мини-приложение"),
        BotCommand(command="myid", description="Мой Telegram ID"),
    ]
    for admin_id in settings.admins:
        try:
            await bot.set_my_commands(admin_commands, scope=BotCommandScopeChat(chat_id=admin_id))
        except TelegramAPIError as exc:
            log.warning("Команды для администратора %s не установлены (он ещё не писал боту?): %s", admin_id, exc)
