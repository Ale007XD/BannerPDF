"""
Роутер заказов.

Содержит:
- FSM OrderStatus(str, Enum)
- transition(order_id, event) — единственная точка изменения статуса
- POST /api/order — создание заказа + подготовка данных для виджета ЮКасса
  (или прямая выдача токена при промокоде 100%)
- GET /api/payment/status/{order_id} — статус для поллинга с фронтенда
- GET /api/templates — список доступных параметров

Ответ POST /api/order (платный):
    {"order_id": "...", "amount_rub": N, "confirmation_token": "...", "payment_id": "..."}

Ответ POST /api/order (промокод 100%):
    {"order_id": "...", "amount_rub": 0, "free": true, "download_token": "..."}

ВАЖНО: прямой UPDATE status в обход transition() запрещён.
"""

import json
import logging
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Annotated, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from ..db import get_db
from ..services import partner_store, promo_store, stat_store
from ..services.config import BANNER_SIZES
from ..services.conversions import record_order_event
from ..services.order_store import save_pending
from ..services.payment import create_payment
from ..services.push_notify import push_new_order
from ..services.sanitizer import sanitize_text_lines, validate_banner_config
from ..services.tg_notify import notify_new_order
from ..services.token_store import create_token

logger = logging.getLogger(__name__)
router = APIRouter()

SITE_PDF_PRICE = int(os.getenv("SITE_PDF_PRICE", "299"))

# Редакция пользовательского соглашения (текст в frontend/index.html, #modal-terms).
# Менять ВМЕСТЕ с текстом соглашения: версия сохраняется в заказе при акцепте.
OFFER_VERSION = "2026-10-03"

_MAX_UA_LEN = 300

# Одна бесплатная правка текста оплаченного макета: окно от paid_at
AMEND_WINDOW_HOURS = 24

# Путь к templates.json (монтируется в /app/templates.json)
TEMPLATES_PATH = os.getenv("TEMPLATES_PATH", "/app/templates.json")

_TOKEN_TTL_MINUTES = 15

# ---------------------------------------------------------------------------
# FSM заказов
# ---------------------------------------------------------------------------
class OrderStatus(str, Enum):
    PENDING      = "pending"
    PAID         = "paid"
    TOKEN_ISSUED = "token_issued"
    EXPIRED      = "expired"

# Допустимые переходы: event → (from_status, to_status)
_TRANSITIONS: dict[str, tuple[str, str]] = {
    "webhook_paid": (OrderStatus.PENDING, OrderStatus.PAID),
    "issue_token":  (OrderStatus.PAID,    OrderStatus.TOKEN_ISSUED),
    "ttl_expired":  (OrderStatus.PENDING, OrderStatus.EXPIRED),
    "ttl_paid":     (OrderStatus.PAID,    OrderStatus.EXPIRED),
}


def transition(order_id: str, event: str) -> OrderStatus:
    """
    Выполняет переход статуса заказа по событию.

    Получает текущий статус из БД, проверяет допустимость перехода,
    обновляет статус атомарно.

    Raises ValueError если переход недопустим или заказ не найден.
    Идемпотентен: если заказ уже в целевом статусе — возвращает его без ошибки.
    """
    if event not in _TRANSITIONS:
        raise ValueError(f"Неизвестное событие FSM: {event!r}")

    from_status, to_status = _TRANSITIONS[event]

    with get_db() as conn:
        row = conn.execute(
            "SELECT status FROM web_orders WHERE id = ?",
            (order_id,),
        ).fetchone()

        if row is None:
            raise ValueError(f"Заказ {order_id} не найден")

        current = row["status"]

        # Идемпотентность: уже в целевом статусе
        if current == to_status:
            logger.info("FSM %s: уже в статусе %s (идемпотент)", order_id, to_status)
            return OrderStatus(to_status)

        # Проверка допустимости перехода
        if current != from_status:
            raise ValueError(
                f"Недопустимый переход FSM для {order_id}: "
                f"event={event!r} требует {from_status!r}, но текущий={current!r}"
            )

        # Обновление статуса
        conn.execute(
            "UPDATE web_orders SET status = ? WHERE id = ?",
            (to_status, order_id),
        )

        # Если переход в PAID — сохраняем paid_at
        if to_status == OrderStatus.PAID:
            conn.execute(
                "UPDATE web_orders SET paid_at = ? WHERE id = ?",
                (datetime.now(timezone.utc).isoformat(), order_id),
            )

    # Оплата пришла по заказу, у которого использование промокода уже вернули: берём его обратно.
    # Вне транзакции выше (у reclaim своё соединение); сбой сюда не пробрасываем: заказ уже оплачен.
    if to_status == OrderStatus.PAID:
        with get_db() as conn:
            paid_row = conn.execute(
                "SELECT config_json, amount_rub FROM web_orders WHERE id = ?", (order_id,)
            ).fetchone()
        record_order_event("order_paid", paid_row["config_json"] if paid_row else None)
        # Бесплатный заказ (промокод 100%) тоже уходит в order_paid; отдельное событие
        # позволяет отделить его от реальной оплаты (order_paid − order_free).
        if paid_row and paid_row["amount_rub"] == 0:
            record_order_event("order_free", paid_row["config_json"])
        try:
            promo_store.reclaim_for_order(order_id)
        except Exception:
            logger.exception("Не удалось взять обратно использование промокода по заказу %s", order_id)

    # Вознаграждение партнёра-типографии за оплаченный заказ. Здесь, а не в webhook: сюда приходят
    # и оплата ЮKassa, и ручная выдача (force_token), и бесплатный заказ (у него сумма 0, начислять нечего).
    # Идемпотентно (UNIQUE order_id); сбой не пробрасываем: заказ уже оплачен, начисление можно досчитать.
    if to_status == OrderStatus.PAID:
        try:
            partner_store.accrue_for_order(order_id)
        except Exception:
            logger.exception("Не удалось начислить вознаграждение партнёру по заказу %s", order_id)

    logger.info("FSM %s: %s → %s (событие=%s)", order_id, from_status, to_status, event)
    return OrderStatus(to_status)


# ---------------------------------------------------------------------------
# Pydantic-схемы
# ---------------------------------------------------------------------------
class TextLine(BaseModel):
    text:  str = Field(..., min_length=1, max_length=200)
    scale: int = Field(default=100, ge=50, le=100)


class OrderRequest(BaseModel):
    """
    Конфиг баннера для заказа.

    size_key XOR (width_mm + height_mm):
    - Либо задан size_key (шаблонный размер)
    - Либо заданы оба: width_mm и height_mm (кастомный размер)
    """
    bg_color:   str
    text_color: str
    font:       str
    text_lines: list[TextLine] = Field(..., min_length=1, max_length=6)
    size_key:   Optional[str] = None
    width_mm:   Optional[int] = Field(None, ge=100, le=3000)
    height_mm:  Optional[int] = Field(None, ge=100, le=3000)
    ref_code:   Optional[str] = None
    promo_code: Optional[str] = None
    # Партнёр-типография (брендированная страница ?partner=<code>). Неизвестный или отключённый
    # партнёр не ошибка: заказ проходит как обычный
    partner_code: Optional[str] = None
    # Явный акцепт на экране проверки макета (чекбокс «проверил(а), принимаю условия»)
    accept_terms: bool = False
    # Метка входа для статистики (страница сайта или yandex / google / direct), не персональные данные
    entry: str = ""

    @field_validator("entry", mode="before")
    @classmethod
    def clean_entry(cls, v):
        return stat_store.clean_label(v)  # некорректную метку отбрасываем, заказ не блокируем

    @model_validator(mode="after")
    def check_size_xor(self):
        has_key    = self.size_key is not None
        has_custom = (self.width_mm is not None) and (self.height_mm is not None)
        if has_key == has_custom:
            raise ValueError("Укажите либо size_key, либо width_mm+height_mm (но не оба варианта)")
        return self

    @field_validator("ref_code")
    @classmethod
    def validate_ref_code(cls, v):
        if v is None:
            return v
        if not re.match(r"^[A-Z0-9]{8}$", v):
            raise ValueError("ref_code должен содержать 8 символов A-Z0-9")
        return v

    @field_validator("partner_code")
    @classmethod
    def validate_partner_code(cls, v):
        # Мусор вместо кода не должен ломать покупку: просто не считаем заказ партнёрским
        return partner_store.normalize_code(v)

    @field_validator("promo_code")
    @classmethod
    def validate_promo_code(cls, v):
        if v is None:
            return v
        cleaned = v.strip().upper()
        if not re.match(r"^[A-Z0-9]{2,20}$", cleaned):
            raise ValueError("Некорректный формат промокода")
        return cleaned


def _client_ip(request: Request) -> str:
    """
    IP клиента. API доступен только через nginx (порт 8000 не публикуется),
    а nginx перезаписывает X-Real-IP значением $remote_addr, поэтому заголовку
    можно доверять; request.client.host за прокси — адрес контейнера nginx.
    """
    real_ip = request.headers.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip[:64]
    return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------------------
# GET /api/templates
# ---------------------------------------------------------------------------
@router.get("/templates")
async def get_templates():
    """Возвращает список доступных размеров, шрифтов и цветов."""
    try:
        with open(TEMPLATES_PATH, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        # Fallback: генерируем из config
        from ..services.config import COLORS, FONTS
        return {
            "sizes": [
                {"key": k, "width_mm": v[0], "height_mm": v[1]}
                for k, v in BANNER_SIZES.items()
            ],
            "fonts": list(FONTS.keys()),
            "colors": [
                {"name": name, "rgb": list(data["rgb"]), "emoji": data["emoji"]}
                for name, data in COLORS.items()
            ],
            "max_lines": 6,
            "safe_zone_mm": 30,
        }


# ---------------------------------------------------------------------------
# POST /api/order
# ---------------------------------------------------------------------------
async def _notify_admin_in_background(order_id: str, **kwargs) -> None:
    """
    Telegram-уведомление админу о новом заказе — ПОСЛЕ ответа клиенту.

    Раньше create_order ждал api.telegram.org (новый TLS-коннект, таймаут 10 с)
    перед ответом, и окно оплаты открывалось на секунды позже, чем нужно.
    Сбой уведомления не влияет на заказ: только запись в лог.
    """
    t0 = time.perf_counter()
    # Web Push (PWA админки) — первым: он быстрый и не зависит от доступности Telegram
    try:
        await push_new_order(
            order_id, kwargs.get("amount_rub", 0), kwargs.get("size_label", ""), kwargs.get("promo_code"),
        )
    except Exception:
        logger.exception("Не удалось отправить Web Push по заказу %s", order_id)
    try:
        tg_message_id = await notify_new_order(order_id=order_id, **kwargs)
        if tg_message_id:
            with get_db() as conn:
                conn.execute(
                    "UPDATE web_orders SET tg_message_id = ? WHERE id = ?",
                    (tg_message_id, order_id),
                )
    except Exception:
        logger.exception("Не удалось отправить TG-уведомление по заказу %s", order_id)
    logger.info("TG-уведомление по заказу %s: %.0f мс", order_id, (time.perf_counter() - t0) * 1000)


def _server_timing(started: float, **parts_ms: float) -> str:
    """Server-Timing для DevTools (вкладка Network → Timing): где ушло время на создание заказа."""
    items = [f"{name};dur={ms:.0f}" for name, ms in parts_ms.items()]
    items.append(f"total;dur={(time.perf_counter() - started) * 1000:.0f}")
    return ", ".join(items)


@router.post("/order")
async def create_order(
    req: OrderRequest, request: Request, background: BackgroundTasks, response: Response,
):
    """
    Создаёт заказ и возвращает данные для оплаты.

    Требует accept_terms=true: пользователь на экране проверки макета подтвердил
    текст/размер и принял соглашение. Время, IP, User-Agent и редакция
    соглашения сохраняются в web_orders как доказательство акцепта.

    Платный флоу:
      1. Валидирует конфиг баннера
      2. Сохраняет заказ в web_orders (status=pending)
      3. Сохраняет config_json в pending_orders (TTL 30 мин)
      4. Создаёт платёж через API ЮКасса
      5. Возвращает {order_id, amount_rub, confirmation_token, payment_id}

    Промокод любого размера резервирует одно использование до создания заказа
    (services/promo_store.py). Скидка меньше 100% идёт по платному флоу с
    уменьшенной суммой; если платёж создать не удалось, использование возвращается.

    Бесплатный флоу (промокод discount=100):
      1–3. То же
      4. Пропускает ЮКасса
      5. FSM: pending → paid → token_issued
      6. Создаёт download_token (TTL 15 мин)
      7. Возвращает {order_id, amount_rub: 0, free: true, download_token}
    """
    started = time.perf_counter()

    if not req.accept_terms:
        raise HTTPException(
            status_code=422,
            detail="Подтвердите, что проверили макет, и примите условия соглашения",
        )

    config = {
        "bg_color":   req.bg_color,
        "text_color": req.text_color,
        "font":       req.font,
        "text_lines": [{"text": line.text, "scale": line.scale / 100} for line in req.text_lines],
    }
    if req.size_key:
        config["size_key"] = req.size_key
    else:
        config["width_mm"]  = req.width_mm
        config["height_mm"] = req.height_mm

    errors = validate_banner_config(config)
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))

    # Санитайзим строки перед сохранением
    config["text_lines"] = sanitize_text_lines(config["text_lines"])
    config["entry"] = req.entry

    # --- Партнёр-типография: только действующий. У одной оплаты один получатель вознаграждения,
    # поэтому при партнёрском заказе реферальный код бота в заказ не пишем ---
    partner = partner_store.get_active_partner(req.partner_code)
    partner_code = partner["code"] if partner else None
    ref_code = None if partner_code else req.ref_code

    # --- Промокод: атомарно резервируем одно использование (скидка любого размера) ---
    promo_discount = 0
    applied_promo: Optional[str] = None

    if req.promo_code:
        try:
            promo_discount = promo_store.reserve(req.promo_code)
        except promo_store.PromoError as e:
            raise HTTPException(status_code=422, detail=str(e))
        applied_promo = req.promo_code

    amount_rub = promo_store.calc_amount(SITE_PDF_PRICE, promo_discount)
    is_free    = amount_rub == 0

    order_id   = str(uuid.uuid4())
    config_str = json.dumps(config, ensure_ascii=False)
    size_label = req.size_key or f"{req.width_mm}×{req.height_mm} мм"
    text_lines_list = [line.text for line in req.text_lines]

    # Сохраняем заказ вместе с фиксацией акцепта
    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO web_orders
                  (id, amount_rub, size_key, ref_code, promo_code, config_json, status, created_at,
                   offer_version, accepted_at, accepted_ip, accepted_ua, discount_rub, partner_code)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    amount_rub,
                    req.size_key or "custom",
                    ref_code,
                    applied_promo,
                    config_str,
                    now_iso,
                    OFFER_VERSION,
                    now_iso,
                    _client_ip(request),
                    request.headers.get("user-agent", "")[:_MAX_UA_LEN],
                    # цена фиксируется в заказе: отчёт по промокодам не зависит от будущей смены цены
                    max(0, SITE_PDF_PRICE - amount_rub),
                    partner_code,
                ),
            )
    except Exception:
        # Заказа нет — вернуть использование некому, кроме нас
        if applied_promo:
            promo_store.release_code(applied_promo)
        raise

    # Сохраняем в pending_orders (TTL-буфер для webhook)
    save_pending(order_id, config)

    # --- Бесплатный заказ (промокод 100%) ---
    if is_free:
        # FSM: pending → paid → token_issued
        transition(order_id, "webhook_paid")
        transition(order_id, "issue_token")

        # Выдаём download_token
        dl_token      = secrets.token_hex(32)
        token_expires = (
            datetime.now(timezone.utc) + timedelta(minutes=_TOKEN_TTL_MINUTES)
        ).isoformat()
        with get_db() as conn:
            conn.execute(
                "INSERT INTO download_tokens (token, order_id, expires_at, used) VALUES (?, ?, ?, 0)",
                (dl_token, order_id, token_expires),
            )

        logger.info(
            "Бесплатный заказ %s (промокод=%s), токен выдан",
            order_id, applied_promo,
        )

        background.add_task(
            _notify_admin_in_background,
            order_id,
            amount_rub=0,
            size_label=size_label,
            lines=text_lines_list,
            font=req.font,
            promo_code=applied_promo,
        )
        response.headers["Server-Timing"] = _server_timing(started)

        return {
            "order_id":       order_id,
            "amount_rub":     0,
            "free":           True,
            "download_token": dl_token,
        }

    # --- Платный заказ ---
    t_yk = time.perf_counter()
    try:
        payment = await create_payment(
            order_id=order_id,
            amount_rub=amount_rub,
            description=(
                "Баннер "
                + (req.size_key or f"{req.width_mm}x{req.height_mm}мм")
                + " — BannerBot"
            ),
        )
    except Exception as e:
        logger.error("Ошибка создания платежа для заказа %s: %s", order_id, e)
        # Платёж не создан — человек ничего не платил, использование промокода возвращаем
        promo_store.release_for_order(order_id)
        raise HTTPException(status_code=500, detail="Ошибка создания платежа. Попробуйте позже.")
    yk_ms = (time.perf_counter() - t_yk) * 1000

    # Сохраняем yookassa_payment_id для сверки в webhook
    with get_db() as conn:
        conn.execute(
            "UPDATE web_orders SET yookassa_payment_id = ? WHERE id = ?",
            (payment["payment_id"], order_id),
        )

    logger.info(
        "Создан заказ %s, размер=%s, сумма=%d руб",
        order_id, req.size_key or f"{req.width_mm}x{req.height_mm}мм", amount_rub,
    )

    # Уведомляем администратора в Telegram после ответа клиенту
    # (no-op если TG_NOTIFY_TOKEN не задан)
    background.add_task(
        _notify_admin_in_background,
        order_id,
        amount_rub=amount_rub,
        size_label=size_label,
        lines=text_lines_list,
        font=req.font,
        promo_code=applied_promo,
    )

    timing = _server_timing(started, yk=yk_ms)
    response.headers["Server-Timing"] = timing
    logger.info("Заказ %s: время ответа %s", order_id, timing)

    return {
        "order_id":           order_id,
        "amount_rub":         amount_rub,
        "confirmation_token": payment["confirmation_token"],
        "payment_id":         payment["payment_id"],
    }


# ---------------------------------------------------------------------------
# POST /api/order/{order_id}/abandon
# ---------------------------------------------------------------------------
@router.post("/order/{order_id}/abandon")
async def abandon_order(order_id: str):
    """
    Клиент закрыл окно оплаты или платёж отклонён: возвращает использование
    промокода, если заказ ещё не оплачен. Идемпотентно. Статус заказа не меняется
    (платёж в ЮKassa остаётся жить, поздняя оплата заберёт использование обратно).

    Доступ по order_id (UUID4, как и у GET /api/payment/status/{id}).
    {"released": true}  — использование возвращено сейчас;
    {"released": false} — возвращать нечего (нет кода, уже возвращено или заказ оплачен).
    """
    with get_db() as conn:
        order = conn.execute("SELECT 1 FROM web_orders WHERE id = ?", (order_id,)).fetchone()
    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    return {"released": promo_store.release_for_order(order_id)}


# ---------------------------------------------------------------------------
# GET /api/payment/status/{order_id}
# ---------------------------------------------------------------------------
@router.get("/payment/status/{order_id}")
async def payment_status(order_id: str):
    """
    Возвращает статус заказа для поллинга фронтендом.

    status:
    - pending      → оплата не получена
    - paid         → оплачен, токен генерируется
    - token_issued → токен готов, можно скачивать
    - expired      → истёк TTL

    Если status='token_issued', также возвращает download_token.
    """
    with get_db() as conn:
        order = conn.execute(
            "SELECT status FROM web_orders WHERE id = ?",
            (order_id,),
        ).fetchone()

    if not order:
        raise HTTPException(status_code=404, detail="Заказ не найден")

    result = {"status": order["status"]}

    if order["status"] == OrderStatus.TOKEN_ISSUED:
        with get_db() as conn:
            token_row = conn.execute(
                "SELECT token FROM download_tokens WHERE order_id = ? AND used = 0",
                (order_id,),
            ).fetchone()

        if token_row:
            result["download_token"] = token_row["token"]

    return result


# ---------------------------------------------------------------------------
# Одна бесплатная правка текста: GET/POST /api/order/{order_id}/amend
# ---------------------------------------------------------------------------
# Идентификатор заказа (UUID4) — тот же секрет, по которому /payment/status
# отдаёт download-токен, поэтому отдельной авторизации правка не вводит.
# Правится ТОЛЬКО текст существующих строк: размер, шрифт, цвета, число строк
# и масштаб остаются из оплаченного заказа, иначе «одна оплата» превратилась бы
# в бесконечный генератор макетов.

class AmendRequest(BaseModel):
    # Те же границы длины строки, что у TextLine в POST /api/order
    text_lines: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        ..., min_length=1, max_length=6
    )


def _load_amendable_order(order_id: str):
    """
    Возвращает строку заказа или кидает HTTPException с причиной отказа.
    404 — нет заказа; 409 — не оплачен / правка уже использована; 410 — окно истекло.
    """
    with get_db() as conn:
        row = conn.execute(
            "SELECT status, paid_at, config_json, amended_at FROM web_orders WHERE id = ?",
            (order_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if row["status"] not in (OrderStatus.PAID, OrderStatus.TOKEN_ISSUED) or not row["paid_at"]:
        raise HTTPException(status_code=409, detail="Заказ не оплачен")
    if row["amended_at"]:
        raise HTTPException(status_code=409, detail="Бесплатная правка уже использована")

    paid_at = datetime.fromisoformat(row["paid_at"])
    if paid_at.tzinfo is None:
        paid_at = paid_at.replace(tzinfo=timezone.utc)
    deadline = paid_at + timedelta(hours=AMEND_WINDOW_HOURS)
    if datetime.now(timezone.utc) > deadline:
        raise HTTPException(
            status_code=410,
            detail=f"Срок бесплатной правки ({AMEND_WINDOW_HOURS} ч после оплаты) истёк",
        )
    return row, deadline


@router.get("/order/{order_id}/amend")
async def get_amend_info(order_id: str):
    """Доступна ли правка и какой текст сейчас в макете (для предзаполнения формы)."""
    row, deadline = _load_amendable_order(order_id)
    config = json.loads(row["config_json"])
    return {
        "can_amend":  True,
        "deadline":   deadline.isoformat(),
        "text_lines": [line["text"] for line in config["text_lines"]],
    }


@router.post("/order/{order_id}/amend")
async def amend_order(order_id: str, req: AmendRequest):
    """
    Заменяет текст строк оплаченного заказа (один раз, в течение 24 ч после оплаты)
    и выдаёт новый download-токен.

    Ответ: {"download_token": "...", "deadline": "..."}
    """
    row, deadline = _load_amendable_order(order_id)
    original_json = row["config_json"]
    config = json.loads(original_json)

    old_lines = config["text_lines"]
    if len(req.text_lines) != len(old_lines):
        raise HTTPException(
            status_code=422,
            detail=f"Число строк менять нельзя: в заказе их {len(old_lines)}",
        )

    new_lines = [
        {"text": text, "scale": old["scale"]}
        for text, old in zip(req.text_lines, old_lines, strict=True)
    ]
    new_config = {**config, "text_lines": new_lines}

    errors = validate_banner_config(new_config)
    if errors:
        raise HTTPException(status_code=422, detail="; ".join(errors))

    sanitized = sanitize_text_lines(new_lines)
    if len(sanitized) != len(old_lines):
        raise HTTPException(status_code=422, detail="Строка не может быть пустой")
    new_config["text_lines"] = sanitized

    if [ln["text"] for ln in sanitized] == [ln["text"] for ln in old_lines]:
        # Правка не расходуется, пока текст реально не изменён
        raise HTTPException(status_code=422, detail="Текст не изменён")

    new_json = json.dumps(new_config, ensure_ascii=False)

    # Атомарно «занимаем» единственную правку: параллельный второй запрос получит rowcount=0
    with get_db() as conn:
        cursor = conn.execute(
            """
            UPDATE web_orders
               SET amended_at = ?, original_config_json = ?, config_json = ?
             WHERE id = ? AND amended_at IS NULL
            """,
            (datetime.now(timezone.utc).isoformat(), original_json, new_json, order_id),
        )
        claimed = cursor.rowcount == 1
    if not claimed:
        raise HTTPException(status_code=409, detail="Бесплатная правка уже использована")

    try:
        token = create_token(order_id)
    except Exception:
        # Токен не выдан — возвращаем правку, чтобы пользователь не потерял её зря
        with get_db() as conn:
            conn.execute(
                """
                UPDATE web_orders
                   SET amended_at = NULL, original_config_json = NULL, config_json = ?
                 WHERE id = ?
                """,
                (original_json, order_id),
            )
        logger.exception("Правка %s: не удалось выдать токен, правка отменена", order_id)
        raise HTTPException(status_code=500, detail="Не удалось сформировать ссылку, попробуйте ещё раз")

    logger.info("Правка текста применена: заказ %s", order_id)
    return {"download_token": token, "deadline": deadline.isoformat()}
