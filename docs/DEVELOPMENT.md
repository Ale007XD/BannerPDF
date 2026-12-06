# Разработка

[← README](../README.md)

## Быстрый старт (локально)

### Требования

- Docker + Docker Compose
- Шрифты TTF лежат в репо (`web/fonts/`: `GolosText-Bold`, `TenorSans-Regular`, `FiraSansCondensed-ExtraBold`, `PTSansNarrow-Bold`, `Caveat-Bold`, лицензии OFL), монтируются в контейнер

> ❌ `FiraSans-Regular.ttf` и `IgraSans-Regular.ttf` на сервере отсутствуют — не использовать.

### 1. Клонирование

```bash
git clone https://github.com/Ale007XD/BannerPDF.git
cd BannerPDF/web
```

### 2. Переменные окружения

Шаблона `.env.example` в репо нет: создайте `web/.env` вручную (полный список переменных: раздел «Переменные окружения»).

```bash
# Минимум: ADMIN_TOKEN, BOT_INTERNAL_SECRET, YOOKASSA_SHOP_ID, YOOKASSA_SECRET_KEY, SITE_BASE_URL
# TG_NOTIFY_TOKEN, TG_ADMIN_CHAT_ID, TG_WEBHOOK_SECRET — для TG-уведомлений
# SMTP_* — для писем партнёрам
```

### 3. Шрифты

Ничего делать не нужно: шрифты в `web/fonts/`. ICC-профиль не нужен: PDF пишется чистым DeviceCMYK без встроенного профиля.

### 4. Запуск

```bash
docker compose up -d --build
```

### 5. Проверка

```bash
# порт 8000 наружу не публикуется (expose), проверка изнутри контейнера, как в деплое
docker exec bannerprint_api python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8000/api/health').read())"
# {"status":"ok","service":"bannerprint"}
```

`default.conf` ссылается на сертификат Let's Encrypt (`/etc/letsencrypt/live/bannerbot.ru/`): без него контейнер nginx локально не стартует. Для разработки хватает контейнера `api` (`docker compose up -d --build api`) и проверки выше; сайт и админка по `https://bannerbot.ru` и `/admin/` работают только на сервере с сертификатом.

---

## Переменные окружения

| Переменная | Описание | Примечание |
|---|---|---|
| `YOOKASSA_SHOP_ID` | ID магазина ЮКасса (числовой) | тест: числовой ID из ЛК |
| `YOOKASSA_SECRET_KEY` | Секретный ключ ЮКасса | тест: `test_...` |
| `SITE_BASE_URL` | Базовый URL сайта | `https://bannerbot.ru` |
| `SITE_PDF_PRICE` | Цена PDF в рублях (читать из env, не хардкодить) | `299` |
| `ADMIN_TOKEN` | Bearer-токен для `/api/admin/*` и `/api/v1/admin/*` | 32 байта |
| `BOT_INTERNAL_SECRET` | Секрет для внутреннего API бота | |
| `TG_NOTIFY_TOKEN` | Токен `@BannerBotInfo_bot` (сигнальный бот) | |
| `TG_ADMIN_CHAT_ID` | chat_id администратора | числовой ID чата, например `123456789` |
| `TG_WEBHOOK_SECRET` | Секрет TG webhook (только A-Z a-z 0-9 - _) | `token_hex(32)` |
| `TG_API_BASE` | Адрес Bot API, если `api.telegram.org` недоступен с сервера (свой релей) | `https://api.telegram.org` |
| `TG_PROXY_URL` | HTTP(S)-прокси для запросов к Telegram (необязательно; для `socks5://` нужен `httpx[socks]`) | `http://user:pass@host:3128` |
| `ALLOWED_ORIGINS` | CORS origins | `https://bannerbot.ru` |
| `WEB_DB_PATH` | Путь к SQLite БД | `/app/data/banner_web.db` |
| `FONTS_DIR` | Директория с TTF-шрифтами | `/app/fonts` |
| `BATCH_DIR` | Временная директория для batch ZIP | `/tmp/bannerprint_batches` |
| `UVICORN_WORKERS` | Справочная переменная из Dockerfile; число воркеров задаёт `CMD` (`--workers 1`), строго 1 | `1` |
| `ORDER_PII_RETENTION_DAYS` | Через сколько дней после оплаты стираются текст макета, IP и User-Agent заказа (`services/retention.py`) | `14` |
| `BATCH_MAX_FILE_BYTES` | Максимальный размер CSV для batch-рендера | `1000000` |
| `FRONTEND_DIR`, `TEMPLATES_PATH` | Каталог статики и путь к `templates.json` внутри контейнера (заданы в Dockerfile) | `/app/frontend`, `/app/templates.json` |
| `VAPID_PRIVATE_KEY` | Приватный ключ Web Push (VAPID). Пусто — push в админку выключен | `genkey`, см. «Web Push» |
| `VAPID_SUBJECT` | Контакт в VAPID-токене (`mailto:` или `https://`) | по умолчанию `SITE_BASE_URL` |
| `SMTP_HOST` | SMTP-сервер для писем типографиям-партнёрам. Пусто — почта выключена, макеты не отправляются | `smtp.example.ru` |
| `SMTP_PORT` | Порт; по умолчанию 465 для `ssl`, 587 для остальных | `465` |
| `SMTP_SECURITY` | `ssl` (по умолчанию, TLS с первого байта), `starttls` или `none` | `ssl` |
| `SMTP_USER`, `SMTP_PASSWORD` | Логин и пароль; без `SMTP_USER` вход не выполняется | |
| `SMTP_FROM` | Адрес отправителя; у его домена должны быть SPF и DKIM, иначе письма уйдут в спам | `BannerBot <noreply@bannerbot.ru>` |
| `PARTNER_MAIL_BCC` | Необязательно: скрытая копия каждого письма партнёру (контроль владельца) | |
| `STATS_UTC_OFFSET_HOURS` | Часовой пояс суток в статистике партнёров (`/admin/partners/`), целое от -12 до 14; по умолчанию `3` (Москва). «Сегодня» и границы месяца считаются по нему, не по UTC | `3` |

---

## Тесты

```bash
PYTHONPATH=. pytest web/tests/ -v

# Только FSM и хранилища (без HTTP)
PYTHONPATH=. pytest web/tests/test_fsm.py web/tests/test_token_store.py web/tests/test_order_store.py -v

# Линтер (как в CI, ruff==0.4.4)
ruff check web/api/ web/tests/
```

Актуальный результат прогона: статус CI в [Actions](https://github.com/Ale007XD/BannerPDF/actions/workflows/ci-web.yml). Локально без Ghostscript часть тестов печатного PDF пропускается (в CI Ghostscript ставится, и они выполняются).

| Группа | Файлы | Что проверяют |
|---|---|---|
| Заказы и оплата | `test_fsm`, `test_order_api`, `test_order_store`, `test_order_amend`, `test_order_consent`, `test_order_latency`, `test_custom_order`, `test_payment_webhook`, `test_token_store`, `test_download_api` | Переходы FSM, создание заказа, акцепт, бесплатная правка текста, webhook, токены скачивания |
| Промокоды | `test_promo`, `test_promo_report` | Резерв, возврат, автовозврат, отчёт |
| Партнёры | `test_partner`, `test_partner_naming`, `test_partner_stats`, `test_partner_frontend`, `test_ops_partner_mail_check`, `test_admin_pages` | Начисления, письма, номер заказа и имя файла, статистика и CSV, `partner.js`, логотипы, навигация админки, скрипт проверки почты |
| Рендер и PDF | `test_preview_api`, `test_renderer_preview`, `test_print_pdf`, `test_diagonal_watermark`, `test_fonts`, `test_sanitizer` | Превью, печатный PDF (чистый CMYK, масштаб 1:1; нужен Ghostscript), шрифты, санитайзер |
| Корп. API | `test_batch_charge`, `test_batch_validation` | Лимиты и валидация batch |
| Сайт и статика | `test_static_site`, `test_site_defaults`, `test_seo_pages`, `test_prefill`, `test_kit_js`, `test_stat`, `test_conversions`, `test_privacy` | Версии ассетов, SEO-страницы, предзаполнение, счётчик, соответствие политики коду |
| Админка и уведомления | `test_admin_audit`, `test_push`, `test_tg_notify`, `test_tg_relay` | Аудит заказа, Web Push, Telegram и Worker |
| Прочее | `test_db_migration`, `test_router_wiring` | Миграции колонок, подключение роутеров |

В `conftest.py` рендер через `ProcessPoolExecutor` замокан: почти все тесты работают без Ghostscript и Docker. Исключение: `test_print_pdf.py` вызывает настоящий Ghostscript и без него пропускается.
