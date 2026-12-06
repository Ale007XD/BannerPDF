# Деплой

[← README](../README.md)

## Деплой на VPS

**VPS:** Linux-сервер с Docker Compose (адрес и пользователь хранятся в секретах GitHub, см. ниже)
**Путь на сервере:** `<DEPLOY_PATH>` (задан в `.github/workflows/deploy-web.yml`)
**URL:** `https://bannerbot.ru`

> Nginx слушает стандартные порты 80 и 443. Webhook Telegram приходит не на отдельный порт, а через Worker Cloudflare на `/api/tg/callback`
> (см. [Telegram через Cloudflare Worker](OPERATIONS.md#telegram-через-cloudflare-worker)).

### Порты docker-compose

| Порт | Сервис |
|---|---|
| **80** | Nginx — редирект на 443 |
| **443** | Nginx — основной сайт (HTTPS) |

### Автоматический деплой (GitHub Actions)

При любом `push` в `main` автоматически запускается `.github/workflows/deploy-web.yml` (CI с ruff и pytest, `ci-web.yml`, идёт отдельно и срабатывает при изменениях в `web/**`):

1. Копирует весь репозиторий на VPS через SCP (в каталог `<DEPLOY_PATH>`; `.env` в репо нет и остаётся на сервере нетронутым)
2. `cd web && docker compose build api && docker compose up -d --force-recreate --remove-orphans`: пересоздаются оба контейнера, поэтому изменения `nginx.conf` и `default.conf` (одиночные bind mount) подхватываются
3. `docker image prune -f`
4. Health check изнутри контейнера: до 12 попыток с паузой 5 с (60 с), при неудаче в лог выводятся последние 50 строк `api`

**Необходимые секреты в GitHub:**

```
VPS_HOST      — IP сервера
VPS_USER      — пользователь для SSH
VPS_SSH_KEY   — приватный SSH-ключ
```

### Файлы вне репо (монтируются как volume)

```
<DEPLOY_PATH>/web/.env   # секреты (в репо нет, деплой его не трогает)
```

Шрифты (`web/fonts/`), `templates.json` и `frontend/` приезжают вместе с репозиторием.

### SSL-сертификат

```
Домен:    bannerbot.ru
Cert:     /etc/letsencrypt/live/bannerbot.ru/fullchain.pem
Key:      /etc/letsencrypt/live/bannerbot.ru/privkey.pem
Выдаёт:   Let's Encrypt, срок 90 дней
```

**Проверка срока** (без root, так же, как видит браузер):

```bash
echo | openssl s_client -connect bannerbot.ru:443 -servername bannerbot.ru 2>/dev/null | openssl x509 -noout -startdate -enddate
```

**Автопродление.** Работает `certbot.timer` (systemd, два запуска в сутки). Certbot продлевает сертификат, когда до конца остаётся меньше 30 дней, в остальные запуски ничего не делает (`status=0/SUCCESS`, `No renewals were attempted`). Конфигурация `/etc/letsencrypt/renewal/bannerbot.ru.conf` использует порт 80 напрямую, поэтому есть хуки:

```
pre_hook  = docker stop bannerprint_nginx    # освободить порт 80
post_hook = docker start bannerprint_nginx   # nginx стартует и читает новый сертификат
```

Следствие: на время продления (секунды, раз в ~60 дней, ночью) сайт и оплата недоступны, а отдельный `nginx -s reload` не нужен.

**Проверка продления.** От обычного пользователя `certbot` и логи `/var/log/letsencrypt` недоступны, нужен root:

```bash
sudo certbot certificates          # срок и пути
sudo certbot renew --dry-run       # пробный прогон; хуки выполняются, nginx остановится на несколько секунд, запускать в тихое время
sudo journalctl -u certbot.service -n 30
```

Чтобы читать журнал без `sudo`: `sudo usermod -aG adm <пользователь>` и перезайти.

**Если продление не сработало.** Признак: за 7–10 дней до конца `notAfter` не сменился (после успешного продления `notBefore` становится свежим). Что делать: `sudo certbot renew --dry-run` покажет причину (порт 80 занят, docker недоступен для root, проблемы с DNS), затем вручную `sudo certbot renew`. Если выдача невозможна, сайт и приём платежей встанут в день окончания.

Дата следующей проверки на момент написания: сертификат выпущен 5 сентября 2026, действует до 4 декабря 2026, продление ожидается около 4 ноября. Убедитесь, что `notBefore` сменился.

### Перезагрузка Nginx без даунтайма

```bash
docker exec bannerprint_nginx nginx -t
docker exec bannerprint_nginx nginx -s reload
```

---

## Nginx и rate limits

| Зона | Лимит | Burst | Эндпоинт |
|---|---|---|---|
| `preview_limit` | 30 req/min/IP | 10 | `POST /api/preview` (правки макета идут подряд; при 429 сайт сам повторяет запрос) |
| `order_limit` | 5 req/min/IP | 2 | `POST /api/order` |
| `download_limit` | 10 req/min/IP | 3 | `GET /api/download/*` |
| `promo_limit` | 20 req/min/IP | 10 | `POST /api/promo/check` (проверка кода при вводе; защита от перебора) |
| `beat_limit` | 120 req/min/IP | 30 | `POST /api/beat` (счётчик; без передачи IP приложению, `access_log off`) |
| `send_limit` | 6 req/min/IP | 3 | `POST /api/partner/send/{order_id}` (кнопка «Отправить в …»: рендер PDF и SMTP; повтор того же заказа ответит без рендера) |

> Все шесть зон применены в `default.conf` точными `location` до общего `/api/`: `location = /api/preview`, `location = /api/order`, `location = /api/promo/check`, `location = /api/beat` и префиксные `location /api/download/` и `location /api/partner/send/` (брендинг `GET /api/partner/{code}` под него не попадает). Точный или более длинный location не наследует настройки `/api/`, поэтому прокси-заголовки в каждом повторены целиком (тест сверяет их с общим блоком).
>
> Зоны не распространяются на `/api/order/{id}/amend`, `/api/order/{id}/abandon` (он возвращает использование промокода, его нельзя душить), `/api/payment/*`, `/api/v1/*` (корпоративный API и batch считаются по ключам, а не по IP) и админку.
>
> Превышение лимита даёт `429`, ответ HTML от nginx. Сайт показывает понятные сообщения: при заказе «Слишком много попыток оформить заказ…», при скачивании «Слишком много запросов» с кнопкой «Скачать ещё раз», превью повторяется само через 2,5 / 5 / 10 секунд (новая правка макета отменяет ожидающий повтор).
> Лимит считается по `$binary_remote_addr`. Если домен проксируется Cloudflare (оранжевое облако), nginx увидит адреса Cloudflare и лимит станет общим для всех посетителей одного узла: тогда нужен `real_ip_header CF-Connecting-IP` с `set_real_ip_from` для диапазонов Cloudflare. Проверка: `curl -sI https://bannerbot.ru | grep -i cf-ray` не должна ничего выводить.
> `nginx.conf` и `default.conf` смонтированы в контейнер одиночными файлами: после `git pull` нужен перезапуск контейнера nginx, а не только reload.

`/admin/` обслуживается отдельным `location /admin/` с `alias /app/frontend/admin/`. Rate limit не применяется — защита на уровне `ADMIN_TOKEN`. `sw.js`, `manifest.json` и иконки PWA отдаются тем же `location`, менять nginx не нужно.

> ❌ `proxy_params` не использовать — вызывает конфликт директив.
> ❌ `listen 443 ssl http2` (устаревший синтаксис) → `listen 443 ssl;` и отдельная директива `http2 on;` (nginx ≥ 1.25.1, уже включена).
> Монтируются два файла: `nginx/nginx.conf` → `/etc/nginx/nginx.conf` и `nginx/default.conf` → `/etc/nginx/conf.d/default.conf`.
