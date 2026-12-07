"""Сквозные проверки API без реального Telegram.

Запуск:  pip install -r requirements-dev.txt  &&  pytest -q
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import httpx
import pytest

from app.config import Settings
from app.main import create_app

TOKEN = "123456:TEST-token-for-tests"
OWNER = 111
CLIENT = 555


class FakeBot:
    """Запоминает всё, что бот «отправил», вместо обращения к Telegram."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.edited: list[dict] = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append({"chat_id": chat_id, "text": text, **kwargs})
        return SimpleNamespace(message_id=len(self.sent), chat=SimpleNamespace(id=chat_id))

    async def edit_message_text(self, text, chat_id=None, message_id=None, **kwargs):
        self.edited.append({"chat_id": chat_id, "message_id": message_id, "text": text, **kwargs})
        return True

    def to(self, chat_id: int) -> list[dict]:
        return [m for m in self.sent if m["chat_id"] == chat_id]


def make_init_data(user_id: int = CLIENT, token: str = TOKEN) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHtest",
        "user": json.dumps({"id": user_id, "first_name": "Анна", "username": "anna"}, separators=(",", ":")),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def tomorrow(settings: Settings) -> str:
    return (datetime.now(settings.tz).date() + timedelta(days=1)).isoformat()


def plain(text: str) -> str:
    """Суммы в тексте разделены неразрывным пробелом — для сравнения меняем на обычный."""
    return text.replace("\xa0", " ")


# id услуг нового прайса (миграция 3)
SUPPORT, GENERAL, RENOVATION, WIN_OUT, WIN_BOTH, SOFA = 16, 17, 18, 19, 20, 21


def promo_on() -> str:
    """PROMO_UNTIL, при котором акции точно действуют и завтра ещё до Нового года."""
    today = datetime.now().date()
    return date(today.year + (1 if today.month >= 7 else 0), 1, 31).isoformat()


def order_payload(settings: Settings, **over) -> dict:
    data = {
        "idempotency_key": uuid.uuid4().hex,
        "items": [{"service_id": SUPPORT, "qty": 75}],  # поддерживающая 75 м²: 9 000 ₽, 3 ч
        "date": tomorrow(settings),
        "time": "10:00",
        "name": "Анна",
        "phone": "+7 (999) 123-45-67",
        "address": "Санкт-Петербург, Невский пр., д. 1, кв. 2",
        "comment": "Код 123, кот",
        "consent": True,
    }
    data.update(over)
    return data


def run(scenario, tmp_path: Path, **settings_over):
    settings = replace(
        Settings(
            bot_token=TOKEN,
            owner_chat_id=OWNER,
            webapp_url="https://example.test",
            bot_mode="off",
            db_path=tmp_path / "test.db",
            crews=2,
            promo_until="",  # акции выключены, кроме тестов акций
        ),
        **settings_over,
    )
    bot = FakeBot()
    app = create_app(settings, bot=bot)

    async def main():
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                client.headers["X-Telegram-Init-Data"] = make_init_data()
                await scenario(client, bot, settings, app)

    asyncio.run(main())


# ---------------------------------------------------------------------------


def test_services_seeded(tmp_path):
    async def scenario(client, bot, settings, app):
        r = await client.get("/api/services")
        assert r.status_code == 200
        services = r.json()
        assert [s["code"] for s in services] == [
            "support", "general_m2", "renovation", "windows_out", "windows_both", "sofa",
        ]  # старый прайс скрыт
        by_code = {s["code"]: s for s in services}
        assert by_code["support"]["price_label"] == "120 ₽/м²" and by_code["support"]["unit"] == "m2"
        assert by_code["general_m2"]["price"] == 180 and by_code["renovation"]["price"] == 350
        assert by_code["windows_out"]["price_label"] == "от 350 ₽/створка"
        assert by_code["windows_both"]["price"] == 650
        assert plain(by_code["sofa"]["price_label"]) == "от 2 500 ₽" and not by_code["sofa"]["is_main"]

        r = await client.post("/api/order", json=order_payload(settings, items=[{"service_id": 1, "qty": 1}]))
        assert r.status_code == 400 and r.json()["code"] == "items"  # старая услуга недоступна

    run(scenario, tmp_path)


def test_order_reaches_owner_and_client(tmp_path):
    async def scenario(client, bot, settings, app):
        r = await client.post("/api/order", json=order_payload(settings, items=[
            {"service_id": SUPPORT, "qty": 75}, {"service_id": WIN_OUT, "qty": 3},
        ]))
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["ok"] and body["order_id"] == 1 and body["duplicate"] is False
        assert body["total"] == 120 * 75 + 350 * 3 and body["discount"] == 0

        owner_msgs = bot.to(OWNER)
        assert len(owner_msgs) == 1
        card = plain(owner_msgs[0]["text"])
        assert "Заказ №1" in card and "Анна" in card and "+7 (999) 123-45-67" in card
        assert "Поддерживающая уборка, 75 м² × 120 ₽" in card
        assert "Мытьё окон снаружи × 3" in card and "от 10 050 ₽" in card and "Квартира" in card
        buttons = [b for row in owner_msgs[0]["reply_markup"].inline_keyboard for b in row]
        texts = [b.text for b in buttons]
        assert any("Принять" in t for t in texts) and any("Отклонить" in t for t in texts)
        contact = next(b for b in buttons if "Написать клиенту" in b.text)
        assert contact.url == f"tg://user?id={CLIENT}"

        client_msgs = bot.to(CLIENT)
        assert len(client_msgs) == 1 and "Заказ №1 получен" in client_msgs[0]["text"]

        order = await app.state.db.get_order(1)
        assert order["status"] == "new" and order["user_id"] == CLIENT
        assert order["owner_message_id"] == 1 and order["phone"] == "+79991234567"

    run(scenario, tmp_path)


def test_slot_gets_blocked(tmp_path):
    async def scenario(client, bot, settings, app):
        day = tomorrow(settings)
        free = {s["time"]: s["free"] for s in (await client.get(f"/api/slots?date={day}&hours=3")).json()["slots"]}
        assert free["10:00"] is True

        # бригад 1: первый заказ 10:00–13:00 занимает 10, 11, 12
        r = await client.post("/api/order", json=order_payload(settings))
        assert r.status_code == 200, r.text

        slots = {s["time"]: s["free"] for s in (await client.get(f"/api/slots?date={day}&hours=3")).json()["slots"]}
        assert slots["10:00"] is False and slots["12:00"] is False
        assert slots["08:00"] is False  # 08–11 пересекается с 10:00
        assert slots["13:00"] is True  # 13–16 свободно
        assert slots["20:00"] is False  # 20+3 > 22: не успеет закончиться

        # второй заказ на то же время — 409
        r2 = await client.post("/api/order", json=order_payload(settings, time="11:00"))
        assert r2.status_code == 409
        assert r2.json()["code"] == "slot_taken"
        assert "заняли" in r2.json()["error"]

    run(scenario, tmp_path, crews=1)


def test_two_crews_allow_two_parallel_orders(tmp_path):
    async def scenario(client, bot, settings, app):
        assert (await client.post("/api/order", json=order_payload(settings))).status_code == 200
        assert (await client.post("/api/order", json=order_payload(settings))).status_code == 200
        r3 = await client.post("/api/order", json=order_payload(settings))
        assert r3.status_code == 409

    run(scenario, tmp_path, crews=2)


def test_rejected_order_frees_slot(tmp_path):
    async def scenario(client, bot, settings, app):
        assert (await client.post("/api/order", json=order_payload(settings))).status_code == 200
        await app.state.db.set_status(1, "rejected", ("new",), by="test")
        assert (await client.post("/api/order", json=order_payload(settings))).status_code == 200

    run(scenario, tmp_path, crews=1)


@pytest.mark.parametrize(
    ("phone", "message"),
    [("", "Укажите телефон"), ("   ", "Укажите телефон"), ("+7 (999) 12", "формате +7")],
)
def test_validation_catches_bad_phone(tmp_path, phone, message):
    async def scenario(client, bot, settings, app):
        r = await client.post("/api/order", json=order_payload(settings, phone=phone))
        assert r.status_code == 422
        body = r.json()
        assert "phone" in body["fields"] and message in body["fields"]["phone"]
        assert await app.state.db.count_orders() == 0
        assert bot.sent == []

    run(scenario, tmp_path)


def test_validation_other_fields(tmp_path):
    async def scenario(client, bot, settings, app):
        r = await client.post("/api/order", json=order_payload(settings, name="", address="", consent=False))
        assert r.status_code == 422
        fields = r.json()["fields"]
        assert fields["name"] == "Укажите имя"
        assert fields["address"] == "Укажите адрес"
        assert "согласие" in fields["consent"]

        two_mains = order_payload(settings, items=[{"service_id": SUPPORT, "qty": 50}, {"service_id": GENERAL, "qty": 50}])
        r = await client.post("/api/order", json=two_mains)
        assert r.status_code == 400 and r.json()["code"] == "items"

        only_sofa = order_payload(settings, items=[{"service_id": SOFA, "qty": 2}])
        r = await client.post("/api/order", json=only_sofa)
        assert r.status_code == 400 and "вид уборки" in r.json()["error"]

        too_small = order_payload(settings, items=[{"service_id": SUPPORT, "qty": 20}])  # 2 400 ₽ < 3 000 ₽
        r = await client.post("/api/order", json=too_small)
        assert r.status_code == 400 and "Минимальный заказ — 3 000 ₽" in plain(r.json()["error"])

        past = order_payload(settings, date=(datetime.now(settings.tz).date() - timedelta(days=1)).isoformat())
        assert (await client.post("/api/order", json=past)).status_code == 400

    run(scenario, tmp_path)


def test_resubmit_does_not_duplicate(tmp_path):
    async def scenario(client, bot, settings, app):
        payload = order_payload(settings)
        r1 = await client.post("/api/order", json=payload)
        r2 = await client.post("/api/order", json=payload)
        assert r1.status_code == r2.status_code == 200
        assert r1.json()["order_id"] == r2.json()["order_id"]
        assert r2.json()["duplicate"] is True
        assert await app.state.db.count_orders() == 1
        assert len(bot.to(OWNER)) == 1  # владельцу ушло одно сообщение

    run(scenario, tmp_path)


def test_rate_limit_five_per_day(tmp_path):
    async def scenario(client, bot, settings, app):
        one_hour = [{"service_id": SUPPORT, "qty": 25}]  # 3 000 ₽, 1 ч
        for hour in ("08:00", "11:00", "14:00", "17:00", "08:00"):
            r = await client.post("/api/order", json=order_payload(settings, time=hour, items=one_hour))
            assert r.status_code == 200, r.text
        r6 = await client.post("/api/order", json=order_payload(settings, time="12:00", items=one_hour))
        assert r6.status_code == 429 and r6.json()["code"] == "rate_limit"

    run(scenario, tmp_path, crews=5)


def test_bad_init_data_rejected(tmp_path):
    async def scenario(client, bot, settings, app):
        client.headers["X-Telegram-Init-Data"] = make_init_data(token="999:other-bot-token")
        r = await client.post("/api/order", json=order_payload(settings))
        assert r.status_code == 401 and r.json()["code"] == "auth"
        del client.headers["X-Telegram-Init-Data"]
        r = await client.post("/api/order", json=order_payload(settings))
        assert r.status_code == 401

    run(scenario, tmp_path)


def test_first_order_discount_and_promo_codes(tmp_path):
    async def scenario(client, bot, settings, app):
        # первая уборка: −10% на весь заказ, автоматически
        q = (await client.post("/api/quote", json={"items": [{"service_id": SUPPORT, "qty": 50}]})).json()
        assert q["base_total"] == 6000 and q["discount"] == 600 and q["total"] == 5400
        assert q["promo"][0]["kind"] == "first"

        r = await client.post("/api/order", json=order_payload(settings, items=[{"service_id": SUPPORT, "qty": 50}]))
        assert r.status_code == 200 and r.json()["total"] == 5400
        card = plain(bot.to(OWNER)[0]["text"])
        assert "Скидка 10% на первую уборку: −600 ₽" in card and "Без скидки: от 6 000 ₽" in card

        # второй заказ: скидки на первую уже нет, работает промокод на уборку после ремонта
        items = [{"service_id": RENOVATION, "qty": 40}, {"service_id": SOFA, "qty": 1}]  # 14 000 + 2 500
        q = (await client.post("/api/quote", json={"items": items, "promo_code": "remont15"})).json()
        assert q["discount"] == 2100 and q["total"] == 14400 and q["code_error"] is None

        q = (await client.post("/api/quote", json={"items": items, "promo_code": "CHIST15"})).json()
        assert q["discount"] == 375  # 15% от химчистки

        q = (await client.post("/api/quote", json={"items": [{"service_id": SUPPORT, "qty": 50}], "promo_code": "CHIST15"})).json()
        assert "Химчистка дивана" in q["code_error"] and q["discount"] == 0

        bad = order_payload(settings, items=items, promo_code="NOPE", time="14:00")
        r = await client.post("/api/order", json=bad)
        assert r.status_code == 400 and r.json()["code"] == "promo_code"

        ok = order_payload(settings, items=items, promo_code="REMONT15", time="14:00")
        r = await client.post("/api/order", json=ok)
        assert r.status_code == 200, r.text
        assert r.json()["total"] == 14400

    run(scenario, tmp_path, promo_until=promo_on())


def test_new_year_gift_and_promos_tab(tmp_path):
    async def scenario(client, bot, settings, app):
        r = await client.get("/api/promos")
        ids = [p["id"] for p in r.json()["promos"]]
        assert ids == ["first", "gift", "repeat", "remont15", "chist15"]
        assert r.json()["promos"][0]["eligible"] is True  # новый клиент

        r = await client.post("/api/order", json=order_payload(settings, items=[{"service_id": GENERAL, "qty": 30}]))
        assert r.status_code == 200, r.text
        order = await app.state.db.get_order(1)
        gift = [it for it in order["items"] if it.get("gift")]
        assert gift and gift[0]["subtotal"] == 0
        assert order["total"] == 5400 - 540  # подарок не мешает скидке на первую уборку
        assert "подарок" in bot.to(OWNER)[0]["text"]

        r = await client.get("/api/promos")
        assert r.json()["promos"][0]["eligible"] is False  # заказ уже есть

    run(scenario, tmp_path, promo_until=promo_on())


def test_promos_off_after_season(tmp_path):
    async def scenario(client, bot, settings, app):
        assert (await client.get("/api/promos")).json()["promos"] == []
        q = (await client.post("/api/quote", json={"items": [{"service_id": GENERAL, "qty": 30}], "promo_code": "REMONT15"})).json()
        assert q["discount"] == 0 and q["code_error"] and not any(it.get("gift") for it in q["items"])

    run(scenario, tmp_path, promo_until="2020-01-31")


def test_big_job_takes_whole_day(tmp_path):
    async def scenario(client, bot, settings, app):
        items = [{"service_id": RENOVATION, "qty": 200}]  # 200 × 6 мин = 20 ч > 14 ч рабочего дня
        q = (await client.post("/api/quote", json={"items": items})).json()
        assert q["big_job"] is True and q["hours"] == 20 and q["occ_hours"] == 14

        day = tomorrow(settings)
        data = (await client.get(f"/api/slots?date={day}&hours=20")).json()
        assert data["big_job"] is True
        free = [s["time"] for s in data["slots"] if s["free"]]
        assert free == ["08:00"]

        r = await client.post("/api/order", json=order_payload(settings, items=items, time="08:00", object_type="office"))
        assert r.status_code == 200, r.text
        card = bot.to(OWNER)[0]["text"]
        assert "Большой объём" in card and "Офис" in card and "точную сумму" in card

        # бригада занята на весь день
        assert (await client.get(f"/api/slots?date={day}&hours=1")).json()["slots"][0]["free"] is False

    run(scenario, tmp_path, crews=1)


def test_static_served(tmp_path):
    async def scenario(client, bot, settings, app):
        r = await client.get("/")
        assert r.status_code == 200 and "Star&nbsp;Clean" in r.text
        assert (await client.get("/app/app.js")).status_code == 200
        assert (await client.get("/health")).json() == {"ok": True}

    run(scenario, tmp_path)
