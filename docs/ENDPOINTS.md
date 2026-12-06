# Эндпоинты сайта и тарифы корп. API

[← README](../README.md)

## API

### Публичные эндпоинты

```
GET  /api/health                   — Healthcheck
GET  /api/templates                — Размеры, шрифты, цвета
POST /api/preview                  — JPEG-превью баннера (30 RPM/IP, burst 10; при 429 сайт повторяет запрос сам)
POST /api/order                    — Создание заказа → {order_id, confirmation_token, amount_rub, payment_id} (5 RPM/IP, burst 2)
POST /api/order/{id}/abandon       — Заказ не оплачен (окно оплаты закрыли): вернуть использование промокода → {released: bool}
POST /api/promo/check              — Проверка промокода → {valid, discount, price, final_price, free} | {valid:false, message}
GET  /api/payment/status/{id}      — Статус заказа (поллинг)
GET  /api/order/{id}/amend         — Доступна ли единственная бесплатная правка текста (24 ч после оплаты) и текущий текст
POST /api/order/{id}/amend         — Применить правку текста; новый PDF по новому токену
POST /api/beat                     — Собственный счётчик событий (204; IP не передаётся и не логируется)
POST /api/payment/callback         — Webhook от ЮКасса (verify_yookassa_payment() ПЕРВЫМ)
GET  /api/download/{token}         — Скачать PDF (10 RPM/IP, burst 3, токен TTL 15 мин и до 3 успешных выдач; 429 токен не расходует)
GET  /api/referral/stats/{code}    — Статистика реферального кода
GET  /api/partner/{code}           — Брендинг партнёра-типографии: название, логотип, цвет, телефон, delivery (auto | button), delivers (кэш 5 мин; 404 — неизвестный или отключён)
POST /api/partner/send/{order_id}  — Кнопка «Отправить в …»: макет оплаченного партнёрского заказа на почту типографии (идемпотентно; 404/409/410/502/503; лимит `send_limit`)
```

### TG Webhook

```
POST /api/tg/callback              — TG inline-кнопки (X-Telegram-Bot-Api-Secret-Token)
```

### Корп. API

```
POST /api/v1/render                — Рендер PDF; X-PDF-Used, X-PDF-Limit в headers
GET  /api/v1/usage                 — Лимиты, счётчики, is_trial
POST /api/v1/batch/submit          — Batch-рендер из CSV
GET  /api/v1/batch/{id}            — Статус задачи
GET  /api/v1/batch/{id}/download   — Скачать ZIP
```

### Внутренние (только бот)

```
POST /api/referral/internal/create  — Создание реф. кода (X-Bot-Secret)
```

### Административные

```
GET        /api/admin/stats                  — Общая статистика
GET        /api/admin/orders                 — Список заказов с пагинацией
GET        /api/admin/funnel                 — Воронка конверсии
GET        /api/admin/events                 — Счётчики событий за ?days=1–365 (страница `/admin/stats/`)
GET        /api/admin/order/{id}/audit       — Аудит заказа: акцепт, текст до и после правки, история выдач
GET        /api/admin/audit/by-payment/{id}  — То же по ID платежа ЮKassa
POST       /api/admin/force_token/{order_id} — Ручная выдача PDF-токена
POST       /api/admin/promo                  — Выдать промокод {discount 1–100, uses 1–1000, code?, expires_in_days?, note?}
GET        /api/admin/promo                  — Список промокодов: остаток, оплачено, статус
GET        /api/admin/promo/report           — Отчёт: итоги, рубли скидок, неиспользованные коды, заказы с кодом ?code=&limit=1–200 (50)
POST       /api/admin/promo/{code}/active    — Включить или отключить промокод {active}
GET        /api/admin/push/config            — Публичный VAPID-ключ для подписки устройства
POST       /api/admin/push/subscribe         — Сохранить подписку устройства (PushSubscription)
POST       /api/admin/push/unsubscribe       — Удалить подписку по endpoint
POST       /api/admin/push/test              — Проверочное уведомление на все устройства
POST/GET   /api/admin/partners               — Создать партнёра-типографию / список с суммами к выплате (подробнее: «Партнёры-типографии»)
PATCH       /api/admin/partners/{code}        — Изменить название, почту, логотип, цвет, ставку, телефон, auto_email (письмо автоматом или по кнопке клиента)
POST/GET   /api/admin/partners/{code}/active|phone|payout, /report, /deliveries/{order_id}/resend — заморозка и восстановление, телефон, выплата, отчёт за месяц (по UTC), повтор письма
GET        /api/admin/partners/stats         — Статистика партнёров за период: ?period=today|week|month|prev_month или ?from=&to=, ?partner=<code>
GET        /api/admin/partners/stats.csv     — То же в CSV: ?kind=orders|days и те же параметры
POST/GET/DELETE /api/v1/admin/keys           — Управление корп. ключами
GET        /api/referral/admin/list          — Список рефереров
POST       /api/referral/admin/payout/{code} — Вывод баланса
```

Все admin-эндпоинты: `Authorization: Bearer <ADMIN_TOKEN>`.
Интерактивная документация: `https://bannerbot.ru/api/docs`

### Пример: создание заказа

```bash
curl -X POST https://bannerbot.ru/api/order \
  -H "Content-Type: application/json" \
  -d '{
    "size_key": "3x2",
    "bg_color": "Белый",
    "text_color": "Черный",
    "font": "Golos Text",
    "text_lines": [
      {"text": "ЛЕТНЯЯ РАСПРОДАЖА", "scale": 100},
      {"text": "Скидки до 70%", "scale": 70}
    ]
  }'
# {"order_id": "uuid4...", "confirmation_token": "...", "amount_rub": 299, "payment_id": "..."}
```

> `text_lines[].scale` — целое число от 50 до 100 (100 = полный размер, 50 = половина).

---

## Корп. API тарифы

| План | PDF | RPM | Цена | Особенность |
|---|---|---|---|---|
| **trial** | 3 | 5 | 0 ₽ | Пожизненный лимит, не сбрасывается. HTTP 402 при исчерпании |
| starter | 100/мес | 10 | 1 900 ₽ | — |
| business | 1 000/мес | 60 | 9 900 ₽ | — |
| enterprise | ∞ | 300 | договор | `pdf_limit = -1` |

**Trial-специфика:**
- `pdf_used` не сбрасывается — `api_key_store.py` не реализует сброс (намеренно)
- При исчерпании → HTTP **402** (не 429) — «Перейдите на платный тариф»
- `GET /api/v1/usage` → `is_trial: true`, `period_start/end: null`
- Выдача — только через adminку `POST /api/v1/admin/keys`
- Бейдж в adminке — зелёный (`.key-plan--trial { background: #e8f5e8; color: #1a6e1a; }`)

**Создать trial-ключ:**

```bash
curl -X POST https://bannerbot.ru/api/v1/admin/keys \
  -H "Authorization: Bearer $ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"plan_id":"trial","label":"Имя","email":"email@example.com"}'
```
