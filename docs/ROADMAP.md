# Выполнено и план

[← README](../README.md)

## Pending tasks

### ✅ Выполнено

- [x] FSM `OrderStatus(Enum)` + `transition()` + guard
- [x] `token_store` → SQLite `download_tokens`
- [x] `order_store` → SQLite `pending_orders`
- [x] Lifespan cleanup просроченных токенов и заказов
- [x] Автодеплой через GitHub Actions + health check
- [x] SSL Let's Encrypt для bannerbot.ru
- [x] Переезд на новый сервер, nginx на стандартных портах 80/443
- [x] Фронтенд: динамический рендер из `/api/templates`, шрифты в кнопках
- [x] Фронтенд: FAB + sticky-бар превью на мобиле, двухколонка на десктопе
- [x] Фронтенд: кастомный размер 100–3000 мм, защита от совпадения цветов
- [x] Фронтенд: футер (Соглашение, Конфиденциальность, Связаться)
- [x] `banner_generator.py`: пропорциональный layout (uniform scale), PDF y_pos через ReportLab
- [x] `banner_generator.py`: вотермарка на JPEG-превью
- [x] Переключение на ЮКасса: `services/payment.py` + `routers/payment.py`
- [x] Запасной провайдер Selfwork удалён: роутер не импортировался (функция проверки подписи лежала в другом модуле), фронт умел только виджет ЮКасса, инструкция переключения называла несуществующие модули. Код остаётся в истории git
- [x] `app.js`: модалка `#modal-pay` с виджетом ЮКасса, очистка контейнера
- [x] E2E флоу: превью → заказ → виджет ЮКасса → webhook → PDF скачан ✅
- [x] TG-уведомления о новых заказах (`@BannerBotInfo_bot` + inline-кнопка «Выдать PDF»)
- [x] TG webhook: Telegram → Cloudflare Worker (`<TG_API_BASE>/tg-hook`) → `/api/tg/callback`; порт 88 не используется
- [x] `do_force_token()` вынесена — вызывается из TG и из adminки
- [x] `tg_message_id` в `web_orders`: после webhook редактируется TG-сообщение («💳 Оплачено»)
- [x] Миграция БД: колонки `yookassa_payment_id` и `tg_message_id`
- [x] Промокоды: таблица `promo_codes`, флоу бесплатной выдачи, TG-уведомление с кодом
- [x] Промокоды: автовозврат неоплаченных использований (abandon, TTL 60 мин, поздняя оплата берёт использование обратно), `order_limit` на `POST /api/order`
- [x] Промокоды: отчёт в админке (рубли скидок, неиспользованные коды, кто и когда применил), `web_orders.discount_rub`
- [x] Тариф **Trial**: `api_plans`, `corp_api.py` (HTTP 402), `admin/index.html` (бейдж + select)
- [x] `scale` int (50–100) в API, float (0–1) в рендерере — конвертация в роутерах
- [x] Боевые ключи ЮКасса установлены — автоматический флоу оплаты полностью работает
- [x] TG-сообщение о заказе меняет статус на «💳 Оплачено» после webhook
- [x] Партнёры-типографии: брендированная страница `?partner=<code>`, 100 ₽ за оплаченный заказ, макет на почту типографии (SMTP), админка, отчёт и выплаты, ссылка с предзаполнением; первый партнёр — «Реклама-Сити» подключён на проде
- [x] Партнёры: боевая почта подтверждена (консольная проверка и письма из реальных заказов)
- [x] Партнёры: телефон типографии в шапке (`tel:`), номер заказа `482-915` и телефон в имени скачиваемого файла, страница `/admin/partners/` (периоды, фильтр, CSV), навигация между страницами админки
- [x] Партнёры: добавление, правка, заморозка и восстановление из админки (`PATCH /api/admin/partners/{code}`)
- [x] Партнёры: письма типографиям в админке (состояние по заказам, поиск по номеру, повтор отправки)
- [x] Партнёры: режим отправки макета «автоматом / по кнопке» (`partners.auto_email`, чекбокс в админке): в режиме «кнопка» на экране после оплаты рядом со скачиванием кнопка «Отправить в …» (`POST /api/partner/send/{order_id}`, идемпотентно, зона `send_limit`), заголовок `X-Partner-Delivery`, статус «кнопку не нажали» в «Письмах типографиям»
- [x] Бесплатная правка текста после оплаты (`/api/order/{id}/amend`), собственный счётчик без cookie (`kit.js`, `/api/beat`), стирание текста и IP через 14 дней
- [x] Nginx: `http2 on;`, зоны лимитов `preview` / `order` / `download` / `promo` / `beat` / `send`
- [x] Очистка `/tmp/bannerprint_batches` по TTL (`batch_worker.cleanup_old_batches`)

### P1 — эксплуатация

- [ ] Автопродление сертификата: около 4 ноября 2026 `notBefore` должен смениться (раздел «SSL-сертификат»); один раз выполнить `sudo certbot renew --dry-run`

### P1 — партнёры

- [ ] Выплата из админки (сейчас через API), удаление партнёра (сейчас прямым SQL)
- [ ] Единая граница месяца: статистика считает сутки по UTC+3, `report` и `payout` по UTC

### P1 — боевые ключи ЮКасса

- [x] Получить боевые `YOOKASSA_SHOP_ID` + `YOOKASSA_SECRET_KEY`
- [x] Обновить `.env` → `docker compose restart api`
- [x] Подтвердить webhook URL в ЛК ЮКасса: `https://bannerbot.ru/api/payment/callback`
- [x] E2E боевой флоу: оплата → webhook → TG «Оплачено» → PDF скачан ✅

### P1 — бот и реферальная программа

- [ ] Бот: таблица `referral_codes(tg_id, ref_code, created_at)` в `banner_bot.db`
- [ ] Бот: команды `/referral`, `/balance`, `/payout`

### P1 — тесты

- [ ] `test_corp_render.py` (verify_key, лимиты, HTTP 429/402, trial исчерпан)
- [ ] `test_batch.py` (submit → статус → download)
- [ ] `stress_test_preview.py` + `.github/workflows/stress_test_preview.yml`

### P2 — улучшения

- [ ] Preview → `image/jpeg` streaming вместо base64 (+33% overhead)
- [ ] Structured JSON logging
- [ ] Postman-коллекция из `/api/docs`
