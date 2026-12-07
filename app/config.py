"""Настройки приложения из переменных окружения (.env)."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

try:  # .env удобен при локальном запуске; в Docker переменные приходят через env_file
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass


class ConfigError(RuntimeError):
    """Ошибка конфигурации — понятное сообщение вместо трейсбэка."""


def _str(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _int(name: str, default: int) -> int:
    raw = _str(name)
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"Переменная {name} должна быть целым числом, сейчас: {raw!r}") from exc


def _int_set(name: str) -> frozenset[int]:
    raw = _str(name)
    result: set[int] = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            result.add(int(part))
        except ValueError as exc:
            raise ConfigError(f"{name}: «{part}» не похоже на Telegram ID (нужны числа через запятую)") from exc
    return frozenset(result)


def _bool(name: str, default: bool = False) -> bool:
    raw = _str(name).lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on", "да"}


def _resolve_db_path() -> Path:
    """DB_PATH, иначе DATA_DIR/starclean.db, иначе data/starclean.db."""
    explicit = _str("DB_PATH")
    if explicit:
        return Path(explicit)
    data_dir = _str("DATA_DIR")
    if data_dir:
        return Path(data_dir) / "starclean.db"
    return Path("data/starclean.db")


@dataclass(frozen=True)
class Settings:
    bot_token: str = ""
    owner_chat_id: int = 0
    admin_ids: frozenset[int] = field(default_factory=frozenset)
    webapp_url: str = "https://localhost"
    manager_username: str = ""  # пусто — контакт менеджера клиентам не показывается
    city: str = "Санкт-Петербург"
    crews: int = 2
    bot_mode: str = "webhook"  # webhook | polling | off
    webhook_secret: str = ""
    db_path: Path = Path("data/starclean.db")
    tz_name: str = "Europe/Moscow"
    slot_first_hour: int = 8
    slot_last_hour: int = 20
    work_end_hour: int = 22
    lead_hours: int = 3
    days_ahead: int = 14
    max_orders_per_day: int = 5
    site_orders_per_phone: int = 3  # заявок с сайта на один номер за 24 часа
    min_order: int = 3000  # минимальная сумма заказа до скидок, ₽ (0 — без ограничения)
    promo_until: str = "2027-01-31"  # последний день предновогодних акций (пусто — акции выключены)
    first_order_discount: int = 10  # скидка на первую уборку, %
    dev_mode: bool = False
    host: str = "0.0.0.0"
    port: int = 8080
    log_level: str = "INFO"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.tz_name)

    @property
    def admins(self) -> frozenset[int]:
        """Кто может управлять заказами: владелец + ADMIN_IDS."""
        ids = set(self.admin_ids)
        if self.owner_chat_id > 0:
            ids.add(self.owner_chat_id)
        return frozenset(ids)

    @property
    def webhook_path(self) -> str:
        return "/tg/webhook"

    @property
    def webhook_url(self) -> str:
        return self.webapp_url.rstrip("/") + self.webhook_path

    @property
    def miniapp_url(self) -> str:
        """Мини-приложение лежит в /app/, корень домена — сайт."""
        return self.webapp_url.rstrip("/") + "/app/"

    @property
    def manager_link(self) -> str:
        return f"https://t.me/{self.manager_username}" if self.manager_username else ""

    @classmethod
    def from_env(cls) -> "Settings":
        bot_mode = (_str("BOT_MODE", "webhook") or "webhook").lower()
        if bot_mode not in {"webhook", "polling", "off"}:
            raise ConfigError("BOT_MODE должен быть webhook, polling или off")

        token = _str("BOT_TOKEN")
        if bot_mode != "off" and (not token or ":" not in token):
            raise ConfigError("Не задан BOT_TOKEN — получите токен у @BotFather и пропишите его в .env")

        owner = _int("OWNER_CHAT_ID", 0)
        if bot_mode != "off" and owner == 0:
            raise ConfigError("Не задан OWNER_CHAT_ID — узнайте свой ID командой /myid в боте")

        webapp_url = _str("WEBAPP_URL").rstrip("/")
        dev_mode = _bool("DEV_MODE")
        if not webapp_url:
            raise ConfigError("Не задан WEBAPP_URL — публичный HTTPS-адрес мини-приложения")
        if not webapp_url.startswith("https://") and not dev_mode:
            raise ConfigError("WEBAPP_URL должен начинаться с https:// — Telegram открывает Mini App только по HTTPS")

        secret = _str("WEBHOOK_SECRET")
        if not secret and token:
            # Детерминированный секрет из токена: не нужно придумывать вручную
            secret = hashlib.sha256(("starclean:" + token).encode()).hexdigest()[:48]
        if secret and not all(c.isalnum() or c in "_-" for c in secret):
            raise ConfigError("WEBHOOK_SECRET может содержать только латиницу, цифры, _ и -")

        settings = cls(
            bot_token=token,
            owner_chat_id=owner,
            admin_ids=_int_set("ADMIN_IDS"),
            webapp_url=webapp_url,
            manager_username=_str("MANAGER_USERNAME").lstrip("@"),
            city=_str("CITY", "Санкт-Петербург"),
            crews=_int("CREWS", 2),
            bot_mode=bot_mode,
            webhook_secret=secret,
            db_path=_resolve_db_path(),
            tz_name=_str("TZ_NAME", "Europe/Moscow"),
            slot_first_hour=_int("SLOT_FIRST_HOUR", 8),
            slot_last_hour=_int("SLOT_LAST_HOUR", 20),
            work_end_hour=_int("WORK_END_HOUR", 22),
            lead_hours=_int("LEAD_HOURS", 3),
            days_ahead=_int("DAYS_AHEAD", 14),
            max_orders_per_day=_int("MAX_ORDERS_PER_DAY", 5),
            site_orders_per_phone=_int("SITE_ORDERS_PER_PHONE", 3),
            min_order=_int("MIN_ORDER", 3000),
            promo_until=_str("PROMO_UNTIL", "2027-01-31"),
            first_order_discount=_int("FIRST_ORDER_DISCOUNT", 10),
            dev_mode=dev_mode,
            host=_str("HOST", "0.0.0.0"),
            port=_int("PORT", 8080),
            log_level=_str("LOG_LEVEL", "INFO").upper(),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.crews < 1:
            raise ConfigError("CREWS должен быть не меньше 1")
        if not (0 <= self.slot_first_hour <= self.slot_last_hour < self.work_end_hour <= 24):
            raise ConfigError("Проверьте SLOT_FIRST_HOUR ≤ SLOT_LAST_HOUR < WORK_END_HOUR ≤ 24")
        if not (1 <= self.days_ahead <= 60):
            raise ConfigError("DAYS_AHEAD должен быть от 1 до 60")
        if self.site_orders_per_phone < 1:
            raise ConfigError("SITE_ORDERS_PER_PHONE должен быть не меньше 1")
        if self.min_order < 0:
            raise ConfigError("MIN_ORDER не может быть отрицательным")
        if not (0 <= self.first_order_discount <= 50):
            raise ConfigError("FIRST_ORDER_DISCOUNT должен быть от 0 до 50 (%)")
        if self.promo_until:
            try:
                date.fromisoformat(self.promo_until)
            except ValueError as exc:
                raise ConfigError("PROMO_UNTIL должен быть датой вида 2027-01-31 или пустым") from exc
        try:
            ZoneInfo(self.tz_name)
        except Exception as exc:  # noqa: BLE001
            raise ConfigError(f"Неизвестная таймзона TZ_NAME={self.tz_name!r}") from exc
