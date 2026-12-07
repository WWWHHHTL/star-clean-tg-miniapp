"""SQLite через aiosqlite: миграции, seed прайса, заказы.

Также служит CLI для обслуживания базы:
    python -m app.db services                      — показать прайс
    python -m app.db set-price support 130         — изменить цену (за м² или за штуку)
    python -m app.db set-duration support 2.4      — изменить длительность (мин на 1 м² или 1 шт.)
    python -m app.db rename sofa "Химчистка дивана (3 места)"
    python -m app.db hide sofa / show sofa         — скрыть/вернуть услугу
    python -m app.db add CODE "Название" 900 --category extra --duration 60 [--unit pcs|m2] [--fixed] [--main] [--max-qty 10] [--icon sparkle] [--sort 220]
    python -m app.db backup /data/backups/starclean-2026-11-15.db
    python -m app.db delete-user 123456789         — удалить все заказы клиента (по запросу)
    python -m app.db delete-phone +79991234567     — то же по телефону (заявки с сайта)
    python -m app.db migrate                       — применить миграции
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from .models import ACTIVE_STATUSES, build_occupancy, slot_is_free

log = logging.getLogger("starclean.db")


class SlotTakenError(Exception):
    """Выбранное время уже занято."""


class RateLimitError(Exception):
    """Превышен лимит заказов: kind = user (Telegram-аккаунт) | phone | ip (сайт)."""

    def __init__(self, kind: str = "user"):
        super().__init__(kind)
        self.kind = kind


class IdempotencyConflictError(Exception):
    """Ключ идемпотентности уже использован другим пользователем."""


# ------------------------------------------------------------------ миграции
# Каждая миграция применяется один раз; номер фиксируется в schema_migrations.
# Чтобы поменять цены «навсегда» (в т.ч. на новых установках) — добавьте новую
# миграцию в конец списка, НЕ редактируйте уже применённые.

MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "Схема: услуги и заказы",
        """
        CREATE TABLE IF NOT EXISTS services (
            id            INTEGER PRIMARY KEY,
            code          TEXT    NOT NULL UNIQUE,
            title         TEXT    NOT NULL,
            price         INTEGER NOT NULL CHECK (price >= 0),
            price_fixed   INTEGER NOT NULL DEFAULT 0,          -- 1 = фиксированная цена, без «от»
            duration_min  INTEGER NOT NULL DEFAULT 60,         -- сколько времени занимает 1 ед.
            category      TEXT    NOT NULL DEFAULT 'other',    -- flat | kitchen | bath | windows | other
            is_main       INTEGER NOT NULL DEFAULT 0,          -- 1 = основная уборка (выбирается одна, без счётчика)
            max_qty       INTEGER NOT NULL DEFAULT 10,
            icon          TEXT    NOT NULL DEFAULT 'sparkle',
            sort          INTEGER NOT NULL DEFAULT 1000,
            is_active     INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS orders (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at       TEXT    NOT NULL,                 -- ISO, UTC
            user_id          INTEGER NOT NULL,                 -- Telegram user_id клиента
            username         TEXT,
            items            TEXT    NOT NULL,                 -- JSON со снимком услуг и цен
            total            INTEGER NOT NULL,                 -- сумма «от»
            has_from         INTEGER NOT NULL DEFAULT 1,       -- 1 = итог «от», 0 = только фиксированные цены
            duration_min     INTEGER NOT NULL,
            hours            INTEGER NOT NULL,                 -- сколько часовых слотов занято
            clean_date       TEXT    NOT NULL,                 -- YYYY-MM-DD (Europe/Moscow)
            clean_time       TEXT    NOT NULL,                 -- HH:MM
            start_hour       INTEGER NOT NULL,
            name             TEXT    NOT NULL,
            phone            TEXT    NOT NULL,
            address          TEXT    NOT NULL,
            comment          TEXT    NOT NULL DEFAULT '',
            status           TEXT    NOT NULL DEFAULT 'new'
                             CHECK (status IN ('new','accepted','rejected','done','cancelled')),
            idempotency_key  TEXT    NOT NULL UNIQUE,
            owner_chat_id    INTEGER,
            owner_message_id INTEGER,
            status_by        TEXT,
            updated_at       TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_orders_day  ON orders (clean_date, status);
        CREATE INDEX IF NOT EXISTS idx_orders_user ON orders (user_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_orders_created ON orders (created_at);
        """,
    ),
    (
        2,
        "Seed: прайс Star Clean",
        """
        INSERT OR IGNORE INTO services
            (id, code, title, price, price_fixed, duration_min, category, is_main, max_qty, icon, sort)
        VALUES
            ( 1, 'flat_1',     'Уборка 1-к. квартиры',        3000, 0, 180, 'flat',    1,  1, 'flat',      10),
            ( 2, 'flat_2',     'Уборка 2-к. квартиры',        3800, 0, 240, 'flat',    1,  1, 'flat',      20),
            ( 3, 'general',    'Генеральная уборка',          3000, 0, 360, 'flat',    1,  1, 'mop',       40),
            ( 4, 'kitchen',    'Уборка кухни',                 800, 0, 120, 'kitchen', 0, 10, 'kitchen',  110),
            ( 5, 'bathroom',   'Уборка ванной комнаты',        750, 0,  90, 'bath',    0, 10, 'bath',     210),
            ( 6, 'toilet',     'Мытьё санузла',                500, 0,  60, 'bath',    0, 10, 'toilet',   220),
            ( 7, 'fridge',     'Мытьё холодильника',           400, 0,  60, 'kitchen', 0, 10, 'fridge',   160),
            ( 8, 'oven',       'Мытьё духовки',                350, 0,  60, 'kitchen', 0, 10, 'oven',     130),
            ( 9, 'microwave',  'Мытьё микроволновой печи',     250, 0,  30, 'kitchen', 0, 10, 'microwave',140),
            (10, 'hood',       'Мытьё вытяжки',                250, 0,  30, 'kitchen', 0, 10, 'hood',     150),
            (11, 'stove',      'Мытьё плиты',                  250, 0,  30, 'kitchen', 0, 10, 'stove',    120),
            (12, 'windows',    'Мытьё окон',                   250, 0,  30, 'windows', 0, 10, 'window',   310),
            (13, 'balcony',    'Мытьё балкона',                600, 0,  90, 'windows', 0, 10, 'balcony',  320),
            (14, 'flat_3',     'Уборка 3-к. квартиры',        3500, 0, 300, 'flat',    1,  1, 'flat',      30),
            (15, 'area_30_40', 'Клининг от 30 до 40 м²',      6000, 1, 300, 'flat',    1,  1, 'area',      50);
        """,
    ),
    (
        3,
        "Прайс по площади, окна по створкам, химчистка, акции",
        """
        ALTER TABLE services ADD COLUMN unit    TEXT    NOT NULL DEFAULT 'pcs';  -- m2 = цена за м², pcs = за штуку
        ALTER TABLE services ADD COLUMN min_qty INTEGER NOT NULL DEFAULT 1;

        ALTER TABLE orders ADD COLUMN object_type TEXT    NOT NULL DEFAULT 'flat';  -- flat | office | cottage
        ALTER TABLE orders ADD COLUMN base_total  INTEGER;                          -- сумма до скидки
        ALTER TABLE orders ADD COLUMN discount    INTEGER NOT NULL DEFAULT 0;
        ALTER TABLE orders ADD COLUMN promo       TEXT;                             -- JSON: применённые акции
        ALTER TABLE orders ADD COLUMN big_job     INTEGER NOT NULL DEFAULT 0;       -- дольше рабочего дня

        -- старый прайс скрываем (в старых заказах он сохранён в items)
        UPDATE services SET is_active = 0;

        -- duration_min = минут на 1 м² (для уборок) или на 1 шт.
        INSERT OR IGNORE INTO services
            (id, code, title, price, price_fixed, duration_min, category, is_main, max_qty, min_qty, unit, icon, sort)
        VALUES
            (16, 'support',      'Поддерживающая уборка',     120, 0, 2.4, 'cleaning', 1, 1000, 10, 'm2',  'flat',    10),
            (17, 'general_m2',   'Генеральная уборка',        180, 0, 4,   'cleaning', 1, 1000, 10, 'm2',  'mop',     20),
            (18, 'renovation',   'Уборка после ремонта',      350, 0, 6,   'cleaning', 1, 1000, 10, 'm2',  'roller',  30),
            (19, 'windows_out',  'Мытьё окон снаружи',        350, 0, 15,  'windows',  0, 50,   1,  'pcs', 'window', 110),
            (20, 'windows_both', 'Мытьё окон с двух сторон',  650, 0, 15,  'windows',  0, 50,   1,  'pcs', 'window', 120),
            (21, 'sofa',         'Химчистка дивана',         2500, 0, 90,  'extra',    0, 5,    1,  'pcs', 'sofa',   210);
        """,
    ),
    (
        4,
        "Заявки с сайта",
        """
        ALTER TABLE orders ADD COLUMN source  TEXT NOT NULL DEFAULT 'tg';  -- tg | site
        ALTER TABLE orders ADD COLUMN ip_hash TEXT;                        -- антиспам сайта, стирается через сутки

        CREATE INDEX IF NOT EXISTS idx_orders_phone ON orders (phone, created_at);
        CREATE INDEX IF NOT EXISTS idx_orders_ip    ON orders (ip_hash, created_at);
        """,
    ),
    # Пример будущей миграции (раскомментируйте и поменяйте номер/цены):
    # (5, "Цены с 01.03.2027", "UPDATE services SET price = 130 WHERE code = 'support';"),
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _row_to_order(row: aiosqlite.Row | sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    order = dict(row)
    try:
        order["items"] = json.loads(order["items"])
    except (TypeError, ValueError):
        order["items"] = []
    order["has_from"] = bool(order.get("has_from"))
    order["big_job"] = bool(order.get("big_job"))
    try:
        order["promo"] = json.loads(order["promo"]) if order.get("promo") else []
    except (TypeError, ValueError):
        order["promo"] = []
    if order.get("base_total") is None:
        order["base_total"] = order["total"]
    order.setdefault("object_type", "flat")
    order.setdefault("discount", 0)
    order.setdefault("source", "tg")
    order.pop("ip_hash", None)  # наружу не отдаём
    return order


def _row_to_service(row) -> dict:
    s = dict(row)
    s["fixed"] = bool(s.pop("price_fixed"))
    s["is_main"] = bool(s["is_main"])
    s["is_active"] = bool(s["is_active"])
    s.setdefault("unit", "pcs")
    s.setdefault("min_qty", 1)
    s["duration_min"] = float(s["duration_min"])
    return s


class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()  # сериализует пишущие транзакции

    # -------------------------------------------------------------- lifecycle

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("База данных не подключена")
        return self._conn

    async def connect(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise RuntimeError(
                f"Не удалось создать папку для базы {self.path.parent!s}: {exc}. "
                "Укажите DATA_DIR (постоянная папка платформы) или DB_PATH."
            ) from exc
        # isolation_level=None — транзакции управляются явно (BEGIN IMMEDIATE)
        self._conn = await aiosqlite.connect(self.path, isolation_level=None)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA busy_timeout=5000")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        log.info("База данных подключена: %s", self.path)

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    async def migrate(self) -> list[int]:
        await self.conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " version INTEGER PRIMARY KEY, description TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        async with self.conn.execute("SELECT version FROM schema_migrations") as cur:
            applied = {r[0] for r in await cur.fetchall()}
        done: list[int] = []
        for version, description, sql in MIGRATIONS:
            if version in applied:
                continue
            log.info("Применяю миграцию %s: %s", version, description)
            script = (
                "BEGIN;\n" + sql + "\n"
                f"INSERT INTO schema_migrations (version, description, applied_at) "
                f"VALUES ({int(version)}, '{description.replace(chr(39), chr(39) * 2)}', '{utc_now().isoformat()}');\n"
                "COMMIT;"
            )
            try:
                await self.conn.executescript(script)
            except Exception:
                await self._safe_rollback()
                log.exception("Миграция %s не применилась", version)
                raise
            done.append(version)
        return done

    async def _safe_rollback(self) -> None:
        try:
            await self.conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass

    # -------------------------------------------------------------- услуги

    async def list_services(self, active_only: bool = True) -> list[dict]:
        sql = "SELECT * FROM services"
        if active_only:
            sql += " WHERE is_active = 1"
        sql += " ORDER BY sort, id"
        async with self.conn.execute(sql) as cur:
            return [_row_to_service(r) for r in await cur.fetchall()]

    async def services_by_ids(self, ids: list[int]) -> dict[int, dict]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        async with self.conn.execute(
            f"SELECT * FROM services WHERE is_active = 1 AND id IN ({marks})", list(ids)
        ) as cur:
            return {r["id"]: _row_to_service(r) for r in await cur.fetchall()}

    # -------------------------------------------------------------- слоты

    async def booked_for_day(self, day: str) -> list[tuple[int, int]]:
        marks = ",".join("?" * len(ACTIVE_STATUSES))
        async with self.conn.execute(
            f"SELECT start_hour, hours FROM orders WHERE clean_date = ? AND status IN ({marks})",
            [day, *ACTIVE_STATUSES],
        ) as cur:
            return [(r[0], r[1]) for r in await cur.fetchall()]

    # -------------------------------------------------------------- заказы

    async def user_history(self, user_id: int) -> dict[str, int]:
        """Сколько у клиента действующих заказов (new/accepted/done) и из них подтверждённых."""
        async with self.conn.execute(
            "SELECT"
            " SUM(CASE WHEN status IN ('new','accepted','done') THEN 1 ELSE 0 END),"
            " SUM(CASE WHEN status IN ('accepted','done') THEN 1 ELSE 0 END)"
            " FROM orders WHERE user_id = ?",
            (user_id,),
        ) as cur:
            active, confirmed = await cur.fetchone()
        return {"active": active or 0, "confirmed": confirmed or 0}

    async def phone_history(self, phone: str) -> dict[str, int]:
        """То же по номеру телефона (для заявок с сайта) — по всем заказам, и из бота тоже."""
        async with self.conn.execute(
            "SELECT"
            " SUM(CASE WHEN status IN ('new','accepted','done') THEN 1 ELSE 0 END),"
            " SUM(CASE WHEN status IN ('accepted','done') THEN 1 ELSE 0 END)"
            " FROM orders WHERE phone = ?",
            (phone,),
        ) as cur:
            active, confirmed = await cur.fetchone()
        return {"active": active or 0, "confirmed": confirmed or 0}

    async def get_order(self, order_id: int) -> dict | None:
        async with self.conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)) as cur:
            return _row_to_order(await cur.fetchone())

    async def create_order(
        self,
        data: dict[str, Any],
        *,
        crews: int,
        work_end: int,
        max_per_day: int,
        max_per_phone: int = 3,
    ) -> tuple[dict, bool]:
        """Атомарно создаёт заказ. Возвращает (заказ, был_ли_дубль).

        Порядок проверок: идемпотентность → антиспам → свободные бригады.
        Антиспам: из Telegram — по user_id; с сайта — по телефону и по IP (хеш).
        """
        source = data.get("source", "tg")
        async with self._lock:
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                async with self.conn.execute(
                    "SELECT * FROM orders WHERE idempotency_key = ?", (data["idempotency_key"],)
                ) as cur:
                    existing = await cur.fetchone()
                if existing is not None:
                    await self.conn.execute("ROLLBACK")
                    same = existing["user_id"] == data["user_id"] and existing["source"] == source
                    if source == "site":
                        same = same and existing["phone"] == data["phone"]
                    if not same:
                        raise IdempotencyConflictError()
                    return _row_to_order(existing), True

                since = (utc_now() - timedelta(hours=24)).isoformat()
                if source == "site":
                    # IP храним только сутки — дальше для антиспама он не нужен
                    await self.conn.execute(
                        "UPDATE orders SET ip_hash = NULL WHERE ip_hash IS NOT NULL AND created_at < ?", (since,)
                    )
                    checks = [("phone", "phone", data["phone"], max_per_phone)]
                    if data.get("ip_hash"):
                        checks.append(("ip", "ip_hash", data["ip_hash"], max_per_day))
                else:
                    checks = [("user", "user_id", data["user_id"], max_per_day)]
                for kind, column, value, limit in checks:
                    async with self.conn.execute(
                        f"SELECT COUNT(*) FROM orders WHERE {column} = ? AND created_at >= ?", (value, since)
                    ) as cur:
                        (recent,) = await cur.fetchone()
                    if recent >= limit:
                        raise RateLimitError(kind)

                occ = build_occupancy(await self.booked_for_day(data["clean_date"]))
                if not slot_is_free(occ, data["start_hour"], data["hours"], crews, work_end):
                    raise SlotTakenError()

                now = utc_now().isoformat()
                cur = await self.conn.execute(
                    """
                    INSERT INTO orders (created_at, user_id, username, items, total, has_from,
                        duration_min, hours, clean_date, clean_time, start_hour,
                        name, phone, address, comment, status, idempotency_key, updated_at,
                        object_type, base_total, discount, promo, big_job, source, ip_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        now,
                        data["user_id"],
                        data.get("username"),
                        json.dumps(data["items"], ensure_ascii=False),
                        data["total"],
                        int(data["has_from"]),
                        data["duration_min"],
                        data["hours"],
                        data["clean_date"],
                        data["clean_time"],
                        data["start_hour"],
                        data["name"],
                        data["phone"],
                        data["address"],
                        data.get("comment", ""),
                        data["idempotency_key"],
                        now,
                        data.get("object_type", "flat"),
                        data.get("base_total", data["total"]),
                        data.get("discount", 0),
                        json.dumps(data.get("promo") or [], ensure_ascii=False),
                        int(bool(data.get("big_job"))),
                        source,
                        data.get("ip_hash"),
                    ),
                )
                order_id = cur.lastrowid
                await self.conn.execute("COMMIT")
            except BaseException:
                await self._safe_rollback()
                raise
        order = await self.get_order(order_id)
        assert order is not None
        return order, False

    async def set_owner_message(self, order_id: int, chat_id: int, message_id: int) -> None:
        async with self._lock:
            await self.conn.execute(
                "UPDATE orders SET owner_chat_id = ?, owner_message_id = ? WHERE id = ?",
                (chat_id, message_id, order_id),
            )

    async def set_status(
        self, order_id: int, new_status: str, allowed_from: tuple[str, ...], by: str | None = None
    ) -> tuple[dict | None, str | None]:
        """Меняет статус, если текущий входит в allowed_from.

        Возвращает (заказ, ошибка): ошибка = 'not_found' | 'bad_status' | None.
        """
        async with self._lock:
            order = await self.get_order(order_id)
            if order is None:
                return None, "not_found"
            if order["status"] not in allowed_from:
                return order, "bad_status"
            await self.conn.execute(
                "UPDATE orders SET status = ?, status_by = ?, updated_at = ? WHERE id = ?",
                (new_status, by, utc_now().isoformat(), order_id),
            )
        return await self.get_order(order_id), None

    async def recent_orders(self, limit: int = 20) -> list[dict]:
        async with self.conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT ?", (limit,)) as cur:
            return [_row_to_order(r) for r in await cur.fetchall()]

    async def orders_for_day(self, day: str) -> list[dict]:
        async with self.conn.execute(
            "SELECT * FROM orders WHERE clean_date = ? ORDER BY start_hour, id", (day,)
        ) as cur:
            return [_row_to_order(r) for r in await cur.fetchall()]

    async def orders_created_since(self, since: datetime) -> list[dict]:
        async with self.conn.execute(
            "SELECT * FROM orders WHERE created_at >= ? ORDER BY id",
            (since.astimezone(timezone.utc).replace(microsecond=0).isoformat(),),
        ) as cur:
            return [_row_to_order(r) for r in await cur.fetchall()]

    async def count_orders(self) -> int:
        async with self.conn.execute("SELECT COUNT(*) FROM orders") as cur:
            (n,) = await cur.fetchone()
        return n


# ====================================================================== CLI


def _cli_connect(path: str) -> sqlite3.Connection:
    if not Path(path).exists():
        sys.exit(f"Файл базы не найден: {path}. Запустите приложение хотя бы раз или выполните `migrate`.")
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _cli_update(conn: sqlite3.Connection, sql: str, params: tuple, code: str) -> None:
    cur = conn.execute(sql, params)
    conn.commit()
    if cur.rowcount == 0:
        sys.exit(f"Услуга с кодом «{code}» не найдена. Список: python -m app.db services")
    print("Готово.")


def main(argv: list[str] | None = None) -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:  # pragma: no cover
        pass
    default_db = os.getenv("DB_PATH", "data/starclean.db")
    parser = argparse.ArgumentParser(prog="python -m app.db", description="Обслуживание базы Star Clean")
    parser.add_argument("--db", default=default_db, help=f"путь к базе (по умолчанию {default_db})")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("migrate", help="применить миграции и seed")
    sub.add_parser("services", help="показать прайс")
    p = sub.add_parser("set-price", help="изменить цену")
    p.add_argument("code")
    p.add_argument("price", type=int)
    p = sub.add_parser("set-duration", help="изменить длительность услуги, мин")
    p.add_argument("code")
    p.add_argument("minutes", type=float)
    p = sub.add_parser("rename", help="переименовать услугу")
    p.add_argument("code")
    p.add_argument("title")
    p = sub.add_parser("hide", help="скрыть услугу из прайса")
    p.add_argument("code")
    p = sub.add_parser("show", help="вернуть услугу в прайс")
    p.add_argument("code")
    p = sub.add_parser("add", help="добавить услугу")
    p.add_argument("code")
    p.add_argument("title")
    p.add_argument("price", type=int)
    p.add_argument("--category", default="extra", choices=["cleaning", "windows", "extra"])
    p.add_argument("--duration", type=float, default=60, help="минут на 1 шт. или на 1 м²")
    p.add_argument("--unit", default="pcs", choices=["pcs", "m2"], help="цена за штуку или за м²")
    p.add_argument("--fixed", action="store_true", help="фиксированная цена (без «от»)")
    p.add_argument("--main", action="store_true", help="вид уборки (выбирается один, считается по площади)")
    p.add_argument("--max-qty", type=int, default=10)
    p.add_argument("--icon", default="sparkle")
    p.add_argument("--sort", type=int, default=1000)
    p = sub.add_parser("backup", help="горячий бэкап базы")
    p.add_argument("dest")
    p = sub.add_parser("delete-user", help="удалить все заказы клиента по Telegram ID")
    p.add_argument("user_id", type=int)
    p = sub.add_parser("delete-phone", help="удалить все заказы клиента по номеру телефона (заявки с сайта)")
    p.add_argument("phone")

    args = parser.parse_args(argv)

    if args.cmd == "migrate":
        async def _run() -> None:
            db = Database(args.db)
            await db.connect()
            try:
                applied = await db.migrate()
                print("Применены миграции:", applied or "нет новых")
            finally:
                await db.close()

        asyncio.run(_run())
        return

    conn = _cli_connect(args.db)
    try:
        if args.cmd == "services":
            rows = conn.execute("SELECT * FROM services ORDER BY sort, id").fetchall()
            print(f"{'id':>3}  {'код':<12} {'цена':>7} {'за':<3} {'мин':>5}  {'кат.':<8} акт.  название")
            for r in rows:
                price = f"{r['price']}" + ("" if r["price_fixed"] else "+")
                unit = "м²" if r["unit"] == "m2" else "шт"
                print(
                    f"{r['id']:>3}  {r['code']:<12} {price:>7} {unit:<3} {r['duration_min']:>5g}  "
                    f"{r['category']:<8} {'да' if r['is_active'] else 'нет':<4}  {r['title']}"
                )
            print("«+» — цена «от». «мин» — минут на 1 м² или на 1 шт.")
        elif args.cmd == "set-price":
            if args.price < 0:
                sys.exit("Цена не может быть отрицательной")
            _cli_update(conn, "UPDATE services SET price = ? WHERE code = ?", (args.price, args.code), args.code)
        elif args.cmd == "set-duration":
            if args.minutes < 1:
                sys.exit("Длительность должна быть больше 0")
            _cli_update(
                conn, "UPDATE services SET duration_min = ? WHERE code = ?", (args.minutes, args.code), args.code
            )
        elif args.cmd == "rename":
            _cli_update(conn, "UPDATE services SET title = ? WHERE code = ?", (args.title, args.code), args.code)
        elif args.cmd in ("hide", "show"):
            _cli_update(
                conn,
                "UPDATE services SET is_active = ? WHERE code = ?",
                (1 if args.cmd == "show" else 0, args.code),
                args.code,
            )
        elif args.cmd == "add":
            try:
                conn.execute(
                    """INSERT INTO services (code, title, price, price_fixed, duration_min, category,
                           is_main, max_qty, min_qty, unit, icon, sort) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        args.code, args.title, args.price, int(args.fixed), args.duration,
                        "cleaning" if args.main else args.category, int(args.main),
                        1000 if args.main else args.max_qty, 10 if args.main else 1,
                        "m2" if args.main else args.unit, args.icon, args.sort,
                    ),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                sys.exit(f"Код «{args.code}» уже занят")
            print("Услуга добавлена.")
        elif args.cmd == "backup":
            dest = Path(args.dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            target = sqlite3.connect(dest)
            with target:
                conn.backup(target)
            target.close()
            print(f"Бэкап сохранён: {dest}")
        elif args.cmd == "delete-user":
            cur = conn.execute("DELETE FROM orders WHERE user_id = ?", (args.user_id,))
            conn.commit()
            conn.execute("VACUUM")
            print(f"Удалено заказов: {cur.rowcount}")
        elif args.cmd == "delete-phone":
            from .models import normalize_phone

            phone = normalize_phone(args.phone)
            if not phone:
                sys.exit("Номер не распознан. Пример: +79991234567")
            cur = conn.execute("DELETE FROM orders WHERE phone = ?", (phone,))
            conn.commit()
            conn.execute("VACUUM")
            print(f"Удалено заказов: {cur.rowcount}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
