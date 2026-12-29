# Backend Lumaleum

Лёгкий HTTP API на стандартной библиотеке Python для облачного браузера Lumaleum.
Использует **Playwright с WebKit** (не Chromium!) для рендеринга страниц
в headless-режиме с мобильным viewport 390×844 и DPR 1 (профиль iPhone).
Постоянный профиль хранится в `~/.config/lumaleum/browser-profile`.

## Почему WebKit, а не Chromium?

- WebKit потребляет значительно меньше памяти и CPU
- Нет тяжёлых процессов GPU/compositor как в Chromium
- Достаточно для рендеринга современных сайтов
- Блокировка трекеров и рекламы через request interception
- Автовыгрузка неактивных вкладок (TTL 5 минут, максимум 2 вкладки)
- После 3 минут простоя постоянный контекст закрывается; следующий запрос поднимает его заново
- Сохранение cookies, авторизаций и проверок между перезапусками через постоянный профиль
- Init-скрипт скрывает признаки автоматизации и задаёт мобильные `navigator` параметры

## Установка на Arch Linux

```bash
cd backend
python -m pip install -r requirements.txt
playwright install webkit
```

## Запуск

```bash
export LUMALEUM_TOKEN='длинный-случайный-токен'
python3 server.py --host 0.0.0.0 --port 8081
```

Для одноразового видимого режима WebKit на ПК используйте `python3 server.py --headful`
или `LUMALEUM_HEADLESS=0 python3 server.py`. По умолчанию сервер остаётся в фоновом режиме.

Если токен не передан, сервер сгенерирует его и сохранит в
`~/.config/lumaleum/token.txt` (права `0600`).

## API

Все эндпоинты, кроме `/api/health`, требуют токен:
заголовок `X-Api-Token` или параметр `?token=`.

- `GET /api/health` — проверка доступности без токена
- `GET /api/status` — информация о сервере
- `GET /api/snapshot?url=...` — HTML DOM-snapshot с inline styles и proxy images
- `POST /api/form` и `POST /api/click` — server-side отправка форм и кликов
- `GET /api/render?url=...&quality=70` — рендеринг страницы, возвращает JPEG-скриншот
  с заголовками `X-Page-Title` (base64) и `X-Page-Url`
- `GET /api/tap?url=...&x=...&y=...` — симуляция тапа по координатам;
  возвращает JSON с действием: `input`, `navigate`, `download`, `clicked`, `none`
- `POST /api/type?url=...&field=...` — ввод текста в поле (тело — plain text)
- `GET /api/scroll?url=...&dy=...` — прокрутка страницы, возвращает новый скриншот
- `GET /api/poll?url=...` — JPEG-кадр с `ETag`; совпадение `If-None-Match` возвращает пустой `304`
- `GET /api/back?url=...` и `GET /api/forward?url=...` — история WebKit, возвращают актуальный `page.url`
- `GET /api/proxy?url=...` — проксирование файлов для скачивания

## Лимиты памяти

В `lumaleum.service` заданы `MemoryHigh=350M` и `MemoryMax=500M`.

## Ограничения

- Для работы нужен Playwright с установленным WebKit
- Рендеринг происходит на сервере; клиент получает только картинки
- Ввод текста работает через нативное поле на клиенте
- Файлы скачиваются через `/api/proxy` напрямую на телефон
