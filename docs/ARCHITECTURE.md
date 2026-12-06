# Архитектура и данные

[← README](../README.md)

## Стек

| Компонент | Технология |
|---|---|
| Backend | FastAPI 0.110+ + Uvicorn (строго 1 worker) |
| Рендер превью | Pillow 10 (JPEG, синхронно через ThreadPoolExecutor) |
| Рендер PDF | ReportLab → Ghostscript 10 (чистый DeviceCMYK без профиля, шрифты в кривых, масштаб 1:1) |
| Executor | `ProcessPoolExecutor(max_workers=2)` — только для GS в batch_worker |
| Frontend | Vanilla HTML/CSS/JS, без фреймворков и сборки |
| База данных | SQLite WAL — `banner_web.db` (отдельная от `banner_bot.db`) |
| Прокси | Nginx 1.25 в Docker — реверс-прокси + статика + rate limits, порты 80/443 |
| Деплой | GitHub Actions → SCP → Docker Compose |
| Оплата | ЮКасса — embedded-виджет, верификация через GET `/v3/payments/{id}` |
| Бот | python-telegram-bot 21 (async), Python 3.11+ |

---

## Архитектура

```
                        ┌──────────────────────────────────────┐
  Браузер               │  Nginx (Docker, порты 80/443)        │
  ──────────────────►   │  • Статика /app/frontend              │
                        │  • Статика /app/frontend/admin/       │
                        │  • Rate limits (preview/order/dl)     │
                        │  • TLS (Let's Encrypt, :443)          │
                        │  • Редирект 80 → https://$host        │
                        │  • /api/ → FastAPI (в т.ч. TG webhook)│
                        └──────────────┬───────────────────────┘
                                       │ proxy_pass :8000
                        ┌──────────────▼───────────────────────┐
                        │  FastAPI (Uvicorn, 1 worker)          │
                        │                                       │
                        │  Роутеры:                             │
                        │  • /api/preview      (Pillow)         │
                        │  • /api/order        (FSM + ЮКасса)  │
                        │  • /api/payment/*    (ЮКасса)        │
                        │  • /api/download/*   (GS)             │
                        │  • /api/admin/*      (force_token)    │
                        │  • /api/promo/check   (код без списания)│
                        │  • /api/partner/*     (брендинг типографий)│
                        │  • /api/beat          (счётчик без IP)│
                        │  • /api/referral/*                    │
                        │  • /api/v1/*         (Corp API)       │
                        │  • /api/tg/callback  (TG webhook)     │
                        │                                       │
                        │  ProcessPoolExecutor(2)               │
                        │  └─ render_pdf_sync()  ◄── GS        │
                        └──────────────┬───────────────────────┘
                                       │
                        ┌──────────────▼───────────────────────┐
                        │  SQLite WAL — banner_web.db           │
                        │  (volume: bannerprint_data)           │
                        └──────────────────────────────────────┘

  ЮКасса webhook ──► POST /api/payment/callback
                         └─ verify через GET /v3/payments/{id}
                         └─ FSM: pending→paid→token_issued
                         └─ editMessageText в TG (@BannerBotInfo_bot, статус «💳 Оплачено»)
                         └─ Клиент получает PDF автоматически (поллинг)
                         └─ партнёрский заказ: +100 ₽ типографии; копия PDF на её почту (SMTP): при скачивании или по кнопке клиента (режим партнёра)

  @BannerPrintBot ────► POST /api/referral/internal/create
                            (X-Bot-Secret)
```

**Ключевые архитектурные решения:**

Uvicorn строго 1 worker — `token_store` и `order_store` в SQLite без внешней синхронизации. 2 воркера = 2 независимых стора = потерянные токены. Пересматривается при переходе на Redis.

Ghostscript CPU-bound. Прямой вызов из asyncio event loop заблокировал бы весь сервер. Решение: `ProcessPoolExecutor(max_workers=2)`, вызов только через executor в `batch_worker.py`.

`token_store` и `order_store` перенесены из in-memory в SQLite — переживают рестарты.

Рендерер — локальная копия `services/banner_generator.py`, не зависит от бота. Web-контейнер полностью автономен.

Пропорциональный layout — `scale = min(1, safe_h * 0.85 / Σh)`, равные отступы `padding = (safe_h - Σh) / (n+1)`. Работает для 1–6 строк и любого соотношения сторон.

`do_force_token()` вынесена из HTTP-эндпоинта — позволяет вызывать без обхода `Depends(require_admin)`.

---

## Структура репозитория

```
BannerPDF/
├── .github/
│   └── workflows/
│       ├── deploy-web.yml        # Деплой сайта при push в main
│       ├── ci-web.yml            # CI: ruff + pytest (Python 3.11, Ghostscript)
│       └── ruff-fix.yml          # Ручной запуск: автоисправление ruff
│
├── API.md                        # Документация корп. API (/api/v1) для клиентов
├── docs/partners/                # Скриншоты для раздела «Партнёры-типографии»
│
├── web/                          # Сайт
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── requirements.txt
│   ├── requirements-test.txt     # pytest, pytest-asyncio (CI ставит поверх основных)
│   ├── ruff.toml                 # known-first-party=['web']
│   ├── pytest.ini                # testpaths=web/tests, PYTHONPATH=.
│   ├── templates.json            # Размеры, шрифты, цвета — источник для GET /api/templates
│   ├── migrate_add_yookassa.py   # Миграция: yookassa_payment_id + tg_message_id
│   ├── migrate_add_trial_plan.py # Миграция: тариф Trial (идемпотентно)
│   ├── fonts/                    # TTF для PDF (в репо, монтируются в контейнер)
│   ├── profiles/                 # ICC-профиль (не используется: PDF пишется в чистом DeviceCMYK)
│   ├── seo/build_pages.py        # Генератор статических SEO-страниц и /privacy/ (python web/seo/build_pages.py)
│   ├── utils/                    # api_check.py, evidence.py: сквозные проверки корп. API по ключу
│   │
│   ├── api/
│   │   ├── main.py               # FastAPI app + lifespan
│   │   ├── db/
│   │   │   ├── __init__.py       # get_db(), init_db()
│   │   │   └── schema.sql        # Схема всех таблиц (включая api_plans с Trial)
│   │   ├── routers/
│   │   │   ├── preview.py        # POST /api/preview
│   │   │   ├── order.py          # FSM + POST /api/order (создаёт платёж ЮКасса)
│   │   │   ├── payment.py        # POST /api/payment/callback (ЮКасса)
│   │   │   ├── download.py       # GET /api/download/{token}
│   │   │   ├── admin.py          # stats|orders|funnel + force_token + order audit + промокоды (выдача, список, отчёт)
│   │   │   ├── promo.py          # POST /api/promo/check — скидка и цена по коду без списания
│   │   │   ├── partner.py        # Партнёры-типографии: GET /api/partner/{code}, POST /api/partner/send/{order_id} (кнопка) + админка /api/admin/partners*
│   │   │   ├── stat.py           # POST /api/beat (счётчик) + GET /api/admin/events
│   │   │   ├── push.py           # /api/admin/push/* — подписка устройств админа (Web Push)
│   │   │   ├── referral.py       # Реферальная программа
│   │   │   ├── corp_api.py       # Корп. API (Trial + платные тарифы)
│   │   │   ├── batch.py          # Batch-рендер
│   │   │   └── tg_webhook.py     # POST /api/tg/callback (TG inline-кнопки)
│   │   └── services/
│   │       ├── banner_generator.py  # create_preview_jpeg(), create_final_pdf()
│   │       │                        # Пропорциональный layout (uniform scale)
│   │       ├── renderer.py          # Адаптер: build_render_data()
│   │       ├── sanitizer.py         # sanitize_text_lines(), validate_banner_config()
│   │       ├── config.py            # FONTS, COLORS, BANNER_SIZES
│   │       ├── payment.py           # ЮКасса: create_payment(), verify_yookassa_payment()
│   │       ├── token_store.py       # create_token(), consume_token() — SQLite
│   │       ├── order_store.py       # save_pending(), get_pending() — SQLite
│   │       ├── stat_store.py        # Счётчик посещений и действий без идентификаторов (stat_counters)
│   │       ├── conversions.py       # Серверные события воронки: оплата и выдача файла
│   │       ├── retention.py         # Стирание текста макета, IP и User-Agent через ORDER_PII_RETENTION_DAYS
│   │       ├── pdf_check.py         # Самопроверка печатного PDF (stdlib)
│   │       ├── push_notify.py       # Web Push (VAPID) админу: push_new_order(), push_order_paid()
│   │       ├── promo_store.py       # промокоды: reserve() атомарно, calc_amount(), release_*, create_promo()
│   │       ├── referral_store.py    # accrue_commission() 15%
│   │       ├── partner_store.py     # партнёры: create_partner(), accrue_for_order() (100 ₽), отчёт, выплаты, учёт отправок
│   │       ├── partner_naming.py    # номер заказа 482-915 и имя файла «Заказ …, скажите его в … по номеру …»
│   │       ├── partner_stats.py     # статистика партнёров за период (сегодня / 7 дней / месяц / даты) и выгрузка в CSV
│   │       ├── partner_delivery.py  # deliver_order_pdf(): письмо с макетом типографии (автоматом при скачивании или по кнопке клиента)
│   │       ├── mailer.py            # SMTP (стандартная библиотека), SMTP_* из env
│   │       ├── api_key_store.py     # generate_key(), verify_key()
│   │       ├── batch_worker.py      # asyncio.Queue + ProcessPoolExecutor
│   │       └── tg_notify.py         # notify_new_order() → message_id, notify_order_paid()
│   │
│   ├── frontend/
│   │   ├── index.html            # Конструктор + модалка #modal-pay (ЮКасса embedded-виджет)
│   │   ├── style.css             # mobile-first, sticky превью, двухколонка ≥820px; правила партнёра `.logo--partner`
│   │   ├── app.js                # конструктор: виджет ЮKassa, поллинг, шрифты, промокоды, правка текста
│   │   ├── kit.js                # Собственный счётчик событий (POST /api/beat), без cookie
│   │   ├── <slug>/index.html     # SEO-страницы (razmery-bannerov, baner-3-na-2 и др.), генерируются seo/build_pages.py
│   │   ├── privacy/, requisites.html  # Политика и реквизиты
│   │   ├── fonts/                # woff2 для сайта (без внешних шрифтов)
│   │   ├── partner.js            # Брендирование под типографию (?partner=<code>), уведомление о передаче макета, кнопка «Отправить в …»
│   │   ├── prefill.js            # Предзаполнение конструктора из адреса (?size=&text1=&bg=&color=&font=)
│   │   ├── partners/             # Логотипы типографий (SVG в UTF-8 / PNG), раздаются как /partners/<файл>
│   │   └── admin/
│   │       ├── index.html        # Adminка: заказы, корп. ключи (Trial бейдж), карточка «Уведомления»; в шапке навигация ЗАКАЗЫ · СТАТИСТИКА · ПАРТНЁРЫ
│   │       ├── stats/index.html  # /admin/stats/: счётчики событий (GET /api/admin/events: воронка, SEO)
│   │       ├── partners/index.html  # /admin/partners/: статистика партнёров за период, выгрузка CSV
│   │       ├── sw.js             # Service worker: только Web Push, без кэша
│   │       ├── manifest.json     # PWA: установка на экран «Домой»
│   │       └── icons/            # 192/512 + maskable 512
│   │
│   ├── nginx/
│   │   ├── nginx.conf            # Глобальные настройки: log_format с обезличенным IP, зоны лимитов
│   │   ├── default.conf          # Server-блоки: 80→443 редирект, 443 HTTPS, http2, точные location с лимитами
│   │   └── partner-redirect.example.conf  # Шаблон: редирект домена типографии на ?partner=<code> (не подключается сам)
│   │                             # Оба файла (nginx.conf, default.conf) монтируются по одному; proxy_params не используется
│   │
│   ├── ops/
│   │   ├── logrotate-bannerbot   # Ротация журналов nginx (14 дней)
│   │   └── partner_mail_check.py # Проверка почты партнёров из контейнера: вход SMTP/IMAP, тестовое письмо
│   │
│   ├── tools/
│   │   └── cf-tg-relay.js        # Cloudflare Worker: релей Telegram ⇄ сайт (не входит в образ)
│   │
│   └── tests/
│       ├── conftest.py
│       ├── test_fsm.py
│       ├── test_token_store.py
│       ├── test_order_store.py
│       ├── test_sanitizer.py
│       ├── test_order_api.py
│       ├── test_payment_webhook.py
│       ├── test_preview_api.py
│       ├── test_renderer_preview.py
│       ├── test_partner.py             # Партнёры: начисления, письма, режим «кнопка», админка, телефон, имя скачиваемого файла
│       ├── test_partner_naming.py      # Номер заказа 482-915, имя файла, Content-Disposition
│       ├── test_partner_stats.py       # Статистика партнёров: периоды, границы суток, CSV
│       ├── test_admin_pages.py         # Навигация между страницами админки, страница партнёров
│       ├── test_partner_frontend.py    # partner.js (в т.ч. кнопка отправки), проводка в index.html/app.js/nginx, SVG-логотипы, политика
│       └── …                           # всего 40 файлов, см. раздел «Тесты»
│
└── bot/                          # Telegram-бот (отдельный контейнер)
    └── ...
```

---

## База данных

SQLite WAL-режим, файл `banner_web.db`. Инициализируется автоматически через `schema.sql`. Хранится в named volume `bannerprint_data`.

```sql
web_orders(
  id TEXT PRIMARY KEY,              -- UUID4
  amount_rub INT, size_key TEXT, ref_code TEXT,
  promo_code TEXT,                  -- применённый промокод (NULL если не использован)
  config_json TEXT,                 -- конфиг баннера, постоянное хранение
  status TEXT,                      -- pending|paid|token_issued|expired
  created_at TEXT, paid_at TEXT,
  yookassa_payment_id TEXT,         -- ID платежа в ЮКасса
  tg_message_id INTEGER,            -- message_id в TG для editMessageText
  offer_version TEXT, accepted_at TEXT,  -- акцепт соглашения на экране проверки
  accepted_ip TEXT, accepted_ua TEXT,    -- IP (X-Real-IP) и User-Agent (≤300 симв.) в момент акцепта
  amended_at TEXT, original_config_json TEXT, -- единственная бесплатная правка текста
  promo_released_at TEXT,           -- использование промокода возвращено (не оплачен / платёж не создан); NULL — удерживается
  discount_rub INTEGER,             -- скидка заказа в рублях: цена сайта на момент заказа − amount_rub; NULL у заказов до отчёта
  partner_code TEXT                 -- партнёр-типография, с чьей страницы пришёл заказ; NULL — обычный заказ
)

download_tokens(token, order_id, expires_at, used, downloads)  -- TTL 15 мин, до 3 успешных выдач (used=1 при исчерпании)
pending_orders(order_id, config_json, expires_at)   -- TTL 30 мин
promo_codes(code, uses_left, expires_at, discount, uses_total, created_at, note, active)
                                                     -- discount: % скидки, 100 → бесплатно; uses_left списывается
                                                     -- при создании заказа (любая скидка), возвращается, если платёж не создан
api_plans(id, name, pdf_limit, rpm_limit, price_rub)
api_keys(id, key_hash, key_prefix, plan_id, label, email, active, pdf_used, period_start)
batch_jobs(id, api_key_id, status, total, done, errors_json, expires_at, charged_at)  -- TTL 1 ч; лимит списывается один раз при первой выдаче ZIP
partners(code PK, name, email, phone, logo_url, accent, reward_rub, active, auto_email, created_at)  -- типографии-партнёры; email на сайт не отдаётся
partner_accruals(id, partner_code FK, order_id UNIQUE, order_amount, reward_rub, created_at, paid_out_at)  -- одно начисление на оплаченный заказ
partner_deliveries(order_id, config_hash, partner_code, created_at, sent_at, error, attempts)  -- письмо с макетом: одна запись на версию макета
push_subscriptions(id, endpoint UNIQUE, p256dh, auth, user_agent, fail_count, created_at, last_ok_at)  -- устройства админа (Web Push)
stat_counters(day, event, page, source, detail, n)  -- суммарные счётчики за день, без идентификаторов
referrers(ref_code, balance_rub, created_at)
referrals(id, referrer_id, order_id, order_amount, commission, ...)
```

### Миграции

Новые таблицы и колонки применяются сами при старте контейнера: `init_db()` выполняет `schema.sql` и `_COLUMN_MIGRATIONS` (`web/api/db/__init__.py`), идемпотентно. Новая колонка = строка в `schema.sql` плюс запись в `_COLUMN_MIGRATIONS`. Ручные скрипты ниже исторические, нужны только для очень старых баз.

```bash
# Колонки yookassa_payment_id и tg_message_id (если БД создана до миграции):
docker compose exec api python -c "
from api.db import get_db
with get_db() as conn:
    for col in ['yookassa_payment_id TEXT', 'tg_message_id INTEGER']:
        try:
            conn.execute(f'ALTER TABLE web_orders ADD COLUMN {col}')
            print(f'OK: {col}')
        except Exception as e:
            print(f'Skip: {e}')
"

# Промокоды (добавлены 2026-03-28):
docker compose exec -T api python << 'EOF'
from api.db import get_db
with get_db() as conn:
    for stmt in [
        'ALTER TABLE web_orders ADD COLUMN promo_code TEXT',
        'CREATE TABLE IF NOT EXISTS promo_codes (code TEXT PRIMARY KEY, uses_left INTEGER NOT NULL DEFAULT 0, expires_at TEXT, discount INTEGER NOT NULL DEFAULT 100)',
    ]:
        try:
            conn.execute(stmt)
            print('OK:', stmt[:60])
        except Exception as e:
            print('Skip:', e)
EOF

# Тариф Trial (если БД создана до добавления плана):
docker compose exec -T api python << 'EOF'
import sys; sys.path.insert(0, '/app')
from api.db import get_db
with get_db() as conn:
    conn.execute("INSERT OR IGNORE INTO api_plans (id, name, pdf_limit, rpm_limit, price_rub) VALUES ('trial', 'Trial', 3, 5, 0)")
    row = conn.execute("SELECT * FROM api_plans WHERE id = 'trial'").fetchone()
    print('OK:', dict(row))
EOF
```

---

## FSM заказов

```
create_order  ──►  PENDING
                      │
         webhook_paid / force_token
                      │
                      ▼
                    PAID
                      │
                issue_token
                      │
                      ▼
               TOKEN_ISSUED

PENDING ──[ttl_expired]──► EXPIRED
PAID    ──[ttl_expired]──► EXPIRED
```

Переход `ttl_expired` описан в таблице FSM, но в боевом коде не вызывается: статус `expired` у заказов практически не встречается, просроченные `pending_orders` убирает фоновый cleanup.

Все переходы — только через `transition(order_id, event)`. Прямой `UPDATE status` в обход FSM запрещён. `force_token` делает оба перехода последовательно: `PENDING→PAID→TOKEN_ISSUED`.

---

## Авторизация

| Уровень | Заголовок | Эндпоинты |
|---|---|---|
| Admin | `Authorization: Bearer <ADMIN_TOKEN>` | `/api/admin/*`, `/api/v1/admin/*` |
| Bot internal | `X-Bot-Secret: <BOT_INTERNAL_SECRET>` | `/api/referral/internal/*` |
| Corp API | `Authorization: Bearer bp_live_<32b base64url>` | `/api/v1/*` |
| ЮКасса webhook | Верификация через GET `/v3/payments/{id}` | `/api/payment/callback` |
| TG webhook | `X-Telegram-Bot-Api-Secret-Token` | `/api/tg/callback` |

**Форматы:**

```
order_id:   UUID4  (36 символов)
token:      32 bytes hex  (64 символа)
ref_code:   8 символов A-Z0-9
api_key:    bp_live_<32 chars base64url>
```

---

## Флоу оплаты (текущий)

ЮКасса embedded-виджет — полностью автоматический флоу, боевые ключи установлены.

```
Платный флоу:
1. Клиент настраивает баннер → нажимает «Получить PDF»
2. POST /api/order → бэкенд создаёт платёж в ЮКасса → {confirmation_token, order_id}
3. Фронтенд открывает модалку #modal-pay → YooMoneyCheckoutWidget(confirmation_token)
4. Клиент оплачивает внутри виджета
5. ЮКасса → POST /api/payment/callback
6. Бэкенд: verify_yookassa_payment() (GET /v3/payments/{id}) → FSM: PENDING→PAID→TOKEN_ISSUED
7. notify_order_paid() → editMessageText в TG (@BannerBotInfo_bot)
8. Поллинг клиента ловит token_issued → PDF скачивается автоматически

Бесплатный флоу (промокод discount=100):
1. Клиент вводит промокод → сайт проверяет его (POST /api/promo/check), кнопка становится «Получить PDF бесплатно»
2. POST /api/order → бэкенд атомарно резервирует использование (uses_left--)
3. FSM: PENDING→PAID→TOKEN_ISSUED без ЮКасса
4. Ответ: {free: true, download_token: "..."}
5. Фронтенд показывает модалку успеха → PDF скачивается мгновенно
6. TG: «✅ PDF выдан автоматически по промокоду XXXX»
```

Заказ со страницы типографии (`partner_code`) идёт тем же флоу; отличия (начисление 100 ₽ на `paid`, копия PDF на почту типографии при скачивании, имя файла с номером заказа) описаны в разделе «Партнёры-типографии».

**Тестовые карты ЮКасса:**

| Карта | Результат |
|---|---|
| `5555 5555 5555 4477` | Успешная оплата |
| `5555 5555 5555 4592` | Отказ |
