# Lumaleum

Версия пакета: **1.0.0.0**.

Полноценный клиент-серверный облачный веб-браузер для **Microsoft Lumia 640 XL**
(Windows 10 Mobile 1703, build 15063, ARMv7). По принципу **Opera Mini / Puffin**:
интерфейс браузера, вкладки, история и закладки живут нативно на Lumia,
а сложная обработка современных сайтов (JS, CSS, TLS 1.3) выполняется
на сервере в лёгком headless WebKit — **без тяжёлого Chromium**.

> Proof of Concept, собранный с помощью ИИ под личное использование на Microsoft Lumia 640 XL
> (Windows 10 Mobile 1703).
> Проект распространяется по принципу «как есть» (as-is) под лицензией **GNU GPL v3**.
> Architecture and code are open for enthusiasts.
>
> Proof of Concept, built with AI for personal use on the Microsoft Lumia 640 XL
> (Windows 10 Mobile 1703). The project is provided «as is» under the
> **GNU GPL v3** license. The architecture and code are open to enthusiasts.

![Build ARM APPX](https://github.com/TheNorovom/Lumaleum/actions/workflows/build.yml/badge.svg)

## Клиент-серверная архитектура

Lumaleum состоит из двух частей:

- **`backend/` — Python API для Arch Linux.** Использует `playwright` с `playwright.webkit`
  для headless-рендеринга страниц в мобильном viewport 390×844 (профиль iPhone).
  Использует постоянный профиль `~/.config/lumaleum/browser-profile` для сохранения куки и авторизаций.
  Блокирует трекеры и рекламу, автовыгружает неактивные вкладки (TTL 5 мин, макс. 2 вкладки);
  после 3 минут простоя постоянный контекст закрывается, а куки сохраняются на диске.
  Отдаёт сжатые JPEG-скриншоты только при изменении страницы. По умолчанию используется нативный HTML-snapshot
  с DOM/CSS-транскодером; скриншот-режим доступен как fallback в настройках. Не использует Chromium.
- **`src/Lumaleum/` — нативный UWP-клиент.** Адресная строка, кнопки «Назад»/
  «Вперёд»/«Обновить», менеджер вкладок, локальные закладки и история.
  Область просмотра отображает серверный рендеринг; тапы и прокрутка
  отправляются на сервер. Поля ввода открывают нативную клавиатуру Lumia,
  файлы скачиваются напрямую через прокси.

Клиент на Lumia общается **только** с вашим backend-сервером.

## Как это работает

```text
┌──────────────────┐         HTTP          ┌──────────────────────┐
│  Lumia 640 XL    │ ◄──────────────────► │  Server (Arch Linux)  │
│  UWP клиент      │                       │  Playwright + WebKit  │
│                  │                       │                       │
│  • Адресная строка│  /api/render         │  • Headless WebKit    │
│  • Вкладки       │  /api/tap            │  • Viewport 390×844   │
│  • История       │  /api/type           │  • Блокировка рекламы │
│  • Закладки      │  /api/scroll         │  • JPEG-сжатие        │
│  • Настройки     │  /api/proxy          │  • Токен auth         │
└──────────────────┘                       └──────────────────────┘
```

1. Пользователь вводит URL в адресной строке; текстовый запрос по умолчанию открывается через Startpage
2. Клиент отправляет `/api/render?url=...` на сервер
3. Сервер рендерит страницу в headless WebKit → возвращает JPEG-скриншот
4. Клиент показывает скриншот; тапы отправляются через `/api/tap`
5. Если тап по полю ввода — клиент открывает нативную клавиатуру,
   текст отправляется через `/api/type`
6. Если тап по ссылке на файл — `/api/proxy` скачивает файл на телефон

## Текущий статус

Реализовано:

- нативная тёмная XAML-оболочка UWP с нативным WebView для HTML-режима и screenshot fallback,
  target/min version `10.0.15063.0`,
  конфигурации `Debug|ARM` и `Release|ARM` с .NET Native;
- браузерный интерфейс: адресная строка, кнопки навигации, менеджер вкладок;
- локальные закладки и история посещений (сохранение в `LocalFolder`);
- экран настроек сервера: адрес, порт, токен, качество сжатия, режим 3G;
- Python backend с токеном (автогенерация в `~/.config/lumaleum/token.txt`);
- headless WebKit рендеринг через Playwright (не Chromium);
- блокировка трекеров и рекламы;
- автовыгрузка неактивных вкладок;
- GitHub Actions: сборка ARM Debug и Release APPX.

## Версии / Changelog

### v1.0.0.0 — первый стабильный релиз

- Стабильная работа клиента на Lumia 640 XL и серверного рендеринга на WebKit.
- Постоянный браузерный профиль, блокировка рекламы и трекеров, навигация «Назад»/«Вперёд».
- Ограничение числа вкладок и автоматическое освобождение ОЗУ после простоя.

## Архитектура

```text
/
├── backend/
│   ├── server.py              # HTTP API, токен auth, прокси
│   ├── browser_engine.py      # Playwright + WebKit рендеринг
│   ├── requirements.txt
│   └── README.md
├── src/
│   └── Lumaleum/
│       ├── App.xaml(.cs)
│       ├── MainPage.xaml(.cs)       # Браузер: адресная строка, навигация
│       ├── BrowserPage.xaml(.cs)    # Область просмотра (серверный рендер)
│       ├── SettingsPage.xaml(.cs)   # Сервер, токен, качество, 3G
│       ├── TabsPage.xaml(.cs)       # Менеджер вкладок
│       ├── HistoryPage.xaml(.cs)    # История посещений
│       ├── BookmarksPage.xaml(.cs)  # Закладки
│       ├── Package.appxmanifest
│       ├── Lumaleum.csproj
│       ├── project.json
│       ├── Models/
│       │   ├── ServerSettings.cs
│       │   ├── TabItem.cs
│       │   ├── HistoryItem.cs
│       │   └── BookmarkItem.cs
│       ├── Services/
│       │   ├── BrowserApiClient.cs
│       │   ├── VisualTree.cs
│       │   ├── HistoryStore.cs
│       │   ├── BookmarkStore.cs
│       │   └── TabManager.cs
│       ├── Networking/
│       │   └── AppNetworkTransport.cs
│       ├── Properties/
│       └── Assets/
├── tests/
│   ├── test_project.py
│   └── test_backend.py
├── scripts/
│   └── verify_appx.ps1
├── .github/workflows/build.yml
├── Lumaleum.sln
├── LICENSE
├── lumaleum.service
└── README.md
```

## Сервер (backend)

Backend написан на стандартной библиотеке Python и использует `playwright` с `webkit`.

Для безопасности запускайте backend внутри домашней локальной сети
или через личный VPN (например, WireGuard).

### Установка на Arch Linux

```bash
cd backend
python -m pip install -r requirements.txt
playwright install webkit
```

### Запуск

```bash
export LUMALEUM_TOKEN='длинный-случайный-токен'
python3 server.py --host 0.0.0.0 --port 8081
```

Для одноразового видимого режима WebKit на ПК используйте `python3 server.py --headful`
или `LUMALEUM_HEADLESS=0 python3 server.py`. По умолчанию сервер остаётся в фоновом режиме.

Если токен не задан, он автоматически генерируется и сохраняется
в `~/.config/lumaleum/token.txt` (права `0600`).

### systemd и лимиты памяти

Шаблон `lumaleum.service` содержит ограничения для WebKit и backend:

```ini
MemoryHigh=350M
MemoryMax=500M
```

### API

Все эндпоинты, кроме `/api/health`, требуют токен:
заголовок `X-Api-Token` или параметр `?token=`.

- `GET /api/health` — проверка доступности без токена;
- `GET /api/status` — информация о сервере;
- `GET /api/snapshot?url=...` — HTML DOM-snapshot для нативного WebView;
- `POST /api/form` и `POST /api/click` — отправка форм и кликов через серверный WebKit;
- `GET /api/render?url=...&quality=70` — рендеринг страницы → JPEG-скриншот
  с заголовками `X-Page-Title` (base64) и `X-Page-Url`;
- `GET /api/tap?url=...&x=...&y=...` — симуляция тапа;
  возвращает JSON с действием (`input`, `navigate`, `download`, `clicked`);
- `POST /api/type?url=...&field=...` — ввод текста в поле;
- `GET /api/scroll?url=...&dy=...` — прокрутка → новый скриншот;
- `GET /api/poll?url=...` — лёгкий polling с `ETag`/`If-None-Match`; неизменный кадр возвращает `304`;
- `GET /api/back?url=...` и `GET /api/forward?url=...` — навигация по истории WebKit → актуальный `page.url`;
- `GET /api/proxy?url=...` — проксирование файлов для скачивания.

Подробности — [backend/README.md](backend/README.md).

## Сборка через GitHub Actions

Workflow запускается при push в `main`, pull request и вручную. Он:

1. устанавливает Visual Studio 2017 Build Tools с UWP- и ARM-инструментами;
2. устанавливает архивный Windows 10 SDK `10.0.15063.468`;
3. запускает юнит-тесты (`python -m unittest discover -s tests`);
4. восстанавливает `Microsoft.NETCore.UniversalWindowsPlatform` через NuGet;
5. создаёт временный self-signed сертификат только для CI-подписи;
6. собирает ARM Debug и Release в APPX;
7. проверяет манифест и подпись, целевую семью `Windows.Mobile 15063`;
8. публикует artifacts `lumaleum-arm-debug` и `lumaleum-arm-release`.

## Локальные зависимости

- Windows 10 с Visual Studio 2017 15.9 и workload Universal Windows Platform;
- Windows 10 SDK `10.0.15063.468`;
- NuGet и MSBuild 15.0;
- Python 3 для юнит-тестов; для backend нужны `playwright` и `playwright install webkit`.

## Установка на Lumia 640 XL

1. Скачать ARM Release APPX, `.cer` и папку `Dependencies/ARM`
   из artifact последнего успешного workflow.
2. Установить `.cer` в доверенные корневые сертификаты устройства
   и включить developer sideloading.
3. Если framework-пакеты ещё не установлены, сначала установить `.appx`
   из `Dependencies/ARM`, затем основной APPX.
4. Указать в настройках приложения адрес и порт backend-сервера и токен.
5. Проверить, что устройство имеет Windows 10 Mobile build 15063 и ARM32.

Без доверенного сертификата и developer unlock установка self-signed APPX невозможна.

## Лицензия

GNU GPL v3. См. [LICENSE](LICENSE).

## Планы

- дополнительные жесты навигации;
- загрузка файлов с прогресс-баром;
- поддержка нескольких серверов;
- сжатие текста (readability mode);
- голосовой ввод.
