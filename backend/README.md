# Backend Lumaleum

Лёгкий HTTP API на стандартной библиотеке Python для облачного браузера Lumaleum.
Использует **Playwright с WebKit** (не Chromium!) для рендеринга страниц
в headless-режиме с мобильным viewport 390×844 (профиль iPhone).
Постоянный профиль хранится в `~/.config/lumaleum/browser-profile`.

## Почему WebKit, а не Chromium?

- WebKit потребляет значительно меньше памяти и CPU
- Нет тяжёлых процессов GPU/compositor как в Chromium
- Достаточно для рендеринга современных сайтов
- Блокировка трекеров и рекламы через request interception
- Автовыгрузка неактивных вкладок (TTL 5 минут, максимум 5 вкладок)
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

Если токен не передан, сервер сгенерирует его и сохранит в
`~/.config/lumaleum/token.txt` (права `0600`).

## API

Все эндпоинты, кроме `/api/health`, требуют токен:
заголовок `X-Api-Token` или параметр `?token=`.

- `GET /api/health` — проверка доступности без токена
- `GET /api/status` — информация о сервере
- `GET /api/render?url=...&quality=70` — рендеринг страницы, возвращает JPEG-скриншот
  с заголовками `X-Page-Title` (base64) и `X-Page-Url`
- `GET /api/tap?url=...&x=...&y=...` — симуляция тапа по координатам;
  возвращает JSON с действием: `input`, `navigate`, `download`, `clicked`, `none`
- `POST /api/type?url=...&field=...` — ввод текста в поле (тело — plain text)
- `GET /api/scroll?url=...&dy=...` — прокрутка страницы, возвращает новый скриншот
- `GET /api/proxy?url=...` — проксирование файлов для скачивания

## Ограничения

- Для работы нужен Playwright с установленным WebKit
- Рендеринг происходит на сервере; клиент получает только картинки
- Ввод текста работает через нативное поле на клиенте
- Файлы скачиваются через `/api/proxy` напрямую на телефон
