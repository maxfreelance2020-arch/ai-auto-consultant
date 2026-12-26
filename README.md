<div align="center">

<img src="web/assets/apex.svg" width="72" alt="APEX">

# APEX AUTO AI

[![CI](https://github.com/maxfreelance2020-arch/ai-auto-consultant/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/maxfreelance2020-arch/ai-auto-consultant/actions/workflows/ci.yml)

**AI-консультант по привозу авто из Японии и Южной Кореи во Владивосток**

*An AI import assistant with a live view of retrieval, tool calls and sales leads.*

[Демо за минуту](#demo) · [Песочница](#sandbox) · [Встраивание](#embed) · [Запуск с ключом](#start) · [Docker](#docker) · [Архитектура](#architecture) · [API](#api) · [English](#english)

`Python 3.11+` · `aiogram 3` · `aiohttp` · `OpenAI SDK` · `SQLite` · `Vanilla JS`

</div>

![Расчёт Honda Fit в чате и структура цены в панели «Рентген ИИ»](docs/preview.png)

<a id="demo"></a>

## Покажите проект за минуту

Откройте **[web/index.html](web/index.html)** из скачанного проекта или разместите содержимое `web/` на статическом хостинге. Сборка, API-ключ и внешний CDN для этого не нужны. Для гарантированного доступа к локальному хранилищу используйте HTTP — некоторые браузеры ограничивают его в режиме `file://`.

```bash
python3 -m http.server 3000 --directory web
```

В браузере откройте `http://127.0.0.1:3000/?mode=demo`. Для показа без интернета скачайте готовый **[dist/apex-auto-ai.html](dist/apex-auto-ai.html)** и откройте его в браузере. Внутри уже есть стили, шрифты, изображения и база знаний.

| Что спросить | Что покажет «Рентген ИИ» |
| --- | --- |
| Сколько выйдет Honda Fit 2021? | Параметры расчёта, суммы и доли пяти статей расходов, кнопку «Скопировать расчёт» |
| А если 2022 год? | Повторный расчёт с изменённым годом |
| Гибридный кроссовер с полным приводом | Honda Vezel и Toyota RAV4 с оценками релевантности и совпавшими тегами |
| Какие гарантии и договор? | Два найденных фрагмента с условиями сделки |
| Подобрать кроссовер до 2 млн | Оценки Toyota Raize и Hyundai Kona |
| Оставить заявку | Форму подтверждения, статус записи и карточку с маской телефона |

На телефоне откройте вкладку **«Под капотом»**. Нажатие на строку раскрывает источник или аргументы функции. Счётчик времени измеряет длительность ответа, включая задержки интерфейса в демо. При открытии диалога анимация волны приостанавливается. Интерфейс учитывает системную настройку уменьшения движения.

> **Демонстрационные данные.** APEX AUTO — вымышленный бренд. Цены, договор, комиссии, курсы и примеры лотов учебные. Используйте тестовые контакты. Смета не является офертой или официальным таможенным расчётом.

<a id="sandbox"></a>

## Live RAG Sandbox

Нажмите **«Настроить БЗ»**. В песочнице можно сразу проверить, как исходные данные влияют на ответ.

1. На вкладке **FAQ** добавьте вопрос «Где выдача ключей?» и ответ «В офисе на набережной». Сохраните и отправьте предложенный вопрос. Раскройте «База знаний» и проверьте найденный фрагмент.
2. На вкладке **Авто** добавьте свой лот, затем запросите расчёт по названию модели.
3. На вкладке **Тарифы** измените комиссию с 70 000 на 80 000 ₽. При прочих равных итог вырастет на 10 000 ₽. Там же можно менять курсы JPY, KRW и EUR.

При сохранении страница начинает новый диалог в локальном режиме. Изменения остаются в `localStorage` под ключом `apex.sandbox.v1`. Если браузер блокирует хранилище, они действуют до перезагрузки. Чтобы вернуться к серверу, нажмите **«Сбросить к стандартной БЗ»** и обновите страницу без `?mode=demo`.

**Мини-CRM** восстанавливает все локальные заявки из `apex.leads.v1` после перезагрузки. В разделе «Карточка лида» доступны счётчик и экспорт в JSON или CSV. На экране номера скрыты частично, **в выгрузке они указаны полностью**. Удалить локальные заявки можно через кнопку режима. Доступа ко всей серверной базе SQLite из браузера нет.

<a id="embed"></a>

## Встраивание в портфолио

Скопируйте содержимое `web/` в `/demo/auto/` на своём сайте. Параметр `?embed=1` скрывает шапку, баннер и подвал, а `?mode=demo` отключает обращения к API. Параметры можно использовать по отдельности.

```html
<iframe src="/demo/auto/?embed=1&amp;mode=demo" title="APEX AUTO AI"
        width="100%" height="720" loading="lazy" allow="clipboard-write"></iframe>
```

Для живого чата уберите `mode=demo`. Сохраняйте завершающий `/` в адресе каталога. Клиент ищет `api/health` и `api/chat` относительно страницы. При проксировании на aiohttp уберите префикс `/demo/auto/` перед пересылкой на сервер и отключите буферизацию потока. Для сессионной cookie с `SameSite=Strict` удобнее разместить чат на том же сайте.

Сервер по умолчанию разрешает встраивание только с того же источника. Для внешнего портфолио задайте в `.env` точные доверенные источники через пробел и перезапустите процесс.

```dotenv
ALLOWED_FRAME_ANCESTORS="'self' https://portfolio.example"
```

Значение `"'none'"` запрещает встраивание. На статическом хостинге настройте директиву `frame-ancestors` в HTTP-заголовке `Content-Security-Policy` средствами самого хостинга.

<a id="start"></a>

## Запуск с LLM за пару минут

Нужны Python 3.11+ с SQLite 3.35+ и ключ провайдера с поддержкой Chat Completions и вызова инструментов. Бесплатные квоты, доступность моделей и региональные ограничения зависят от провайдера.

**1. Установите зависимости.** Если проект уже распакован, начните с создания окружения в его корне.

```bash
git clone https://github.com/maxfreelance2020-arch/ai-auto-consultant.git
cd ai-auto-consultant
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

В PowerShell используйте `py -3.11 -m venv .venv`, `.venv\Scripts\Activate.ps1` и `Copy-Item .env.example .env` при отсутствии `.env`.

**2. Настройте провайдера (по умолчанию DeepSeek).** Получите ключ в [DeepSeek Platform](https://platform.deepseek.com/api_keys) (или в совместимом шлюзе вроде ProxyAPI / OpenRouter / Groq) и впишите его в `OPENAI_API_KEY` внутри `.env`. В `.env.example` уже преднастроены **DeepSeek (`deepseek-chat`)** и гибридный режим ответов (`LLM_MODE=hybrid`): модель свободно отвечает на любые вопросы про привоз авто, аукционы и подбор, а при расчёте конкретной машины обязательно вызывает калькулятор `calculate_car_cost` и опирается на базу знаний.

| Провайдер | `OPENAI_BASE_URL` | `OPENAI_MODEL` |
| --- | --- | --- |
| DeepSeek *(по умолчанию)* | `https://api.deepseek.com/v1` | `deepseek-chat` (или `deepseek-reasoner`) |
| ProxyAPI (DeepSeek за ₽) | `https://api.proxyapi.ru/deepseek/v1` | `deepseek-chat` |
| OpenRouter | `https://openrouter.ai/api/v1` | Например `deepseek/deepseek-chat-v3-0324:free` или другая модель с `tools` |
| Groq | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` | Например `gemini-2.5-flash` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| GigaChat | URL доверенного OpenAI-совместимого шлюза | Алиас модели, настроенный в шлюзе |

Для строгого режима «только факты из `data/knowledge_base.json`» задайте `LLM_MODE=strict`. Если провайдер не поддерживает принудительный `tool_choice` по имени функции, бот автоматически переключится на `tool_choice="auto"` (или задайте `LLM_TOOL_CHOICE=auto` сразу). Шлюз для GigaChat должен сам обслуживать OAuth, сертификаты и преобразование `tools` / `tool_choice`. Не отправляйте ключ одного провайдера на адрес другого. В облачной среде разрешите домен выбранного API и привяжите ключ к нему.

**3. Запустите веб-чат и, по желанию, бота.**

```bash
python -m bot
```

Откройте `http://127.0.0.1:3000`. На панели сверху появится «Онлайн · ИИ». Этот статус означает, что на сервере настроен ключ. Работоспособность провайдера проверяется первым вопросом. Если ключа нет, веб-страница автоматически запустит симулятор. При сбое обычного запроса интерфейс явно отметит переход в демо. После восстановления сервера перезагрузите страницу. При неопределённом результате отправки заявки клиент не дублирует данные локально.

Для разового перехода с Groq на OpenAI в Bash, если отдельный ключ OpenAI уже задан в переменной `OPENAI_DIRECT_KEY`, выполните одну команду вместо обычного запуска.

```bash
OPENAI_API_KEY="${OPENAI_DIRECT_KEY:?Set OPENAI_DIRECT_KEY}" OPENAI_BASE_URL=https://api.openai.com/v1 OPENAI_MODEL=gpt-4o-mini OPENAI_STT_MODEL=whisper-1 INPUT_RUB_PER_MILLION='' OUTPUT_RUB_PER_MILLION='' python -m bot
```

Значения окружения имеют приоритет над `.env`. Укажите цены ввода и вывода за миллион токенов в рублях в `INPUT_RUB_PER_MILLION` и `OUTPUT_RUB_PER_MILLION`. В примере оба равны нулю для бесплатной квоты. Если тариф неизвестен, очистите оба значения. Тогда в панели будет «н/д». Для расчёта суммируются токены всех завершений одного запроса. Биллинг провайдера может отличаться.

### Telegram, пошаговая заявка и Whisper

1. Создайте бота через [@BotFather](https://t.me/BotFather). Добавьте `TELEGRAM_BOT_TOKEN` в закрытые настройки процесса или локальный `.env`. Для polling нужен также ключ LLM.
2. Менеджер должен запустить бота в личке или добавить его в группу. Укажите числовой `MANAGER_CHAT_ID`, в том числе отрицательный ID для группы. Перезапустите `python -m bot`. Используйте один экземпляр polling на токен.
3. В личном чате отправьте `/start`. Из меню можно рассчитать стоимость, подобрать кроссовер, узнать о гарантиях или оставить заявку. Пока ИИ отвечает, бот показывает «печатает».

**Заявка.** Нажмите «📝 Оставить заявку» или отправьте `/lead`. Бот собирает данные по шагам (FSM) — имя → телефон → пожелания → бюджет. Телефон можно ввести вручную или передать свой контакт по кнопке. Проверьте карточку и выберите «✅ Подтвердить» или «❌ Отменить». Срок действия черновика — 10 минут. Сохранены команды `/confirm`, `/cancel` и короткая форма `/lead Тест | +70000000000 | Honda Fit | 1200000`.

**Голос.** У DeepSeek и OpenRouter нет Whisper-эндпоинта `audio/transcriptions`, поэтому при работе с ними бот автоматически переходит в текстовый режим и не падает на голосовых. Чтобы включить распознавание голоса (OGG до 60 секунд и 10 МиБ) вместе с DeepSeek, укажите отдельный Whisper-провайдер в `STT_BASE_URL` и `STT_API_KEY` (например, бесплатный Groq `https://api.groq.com/openai/v1` и `OPENAI_STT_MODEL=whisper-large-v3-turbo`). Для OpenAI укажите `whisper-1`. Отключить голос принудительно можно через `STT_ENABLED=false`.

**Хранение.** В веб-чате согласие запрашивается в форме. Модель получает подтверждённые поля, сервер проверяет их точное совпадение после нормализации, затем создаёт запись. Без настроенного менеджера заявка остаётся в SQLite со статусом `disabled`. При ошибке отправки статус — `unconfirmed`, при принятии сообщения Telegram — `sent`. Одинаковая заявка в пределах суток UTC сохраняется один раз.

<a id="docker"></a>

### Docker

Для запуска из корня проекта нужны Docker и Compose 2.24+. Без `.env` доступна браузерная демонстрация. Для живого чата заполните `.env` перед запуском.

```bash
docker compose up --build -d --wait
curl -sS http://127.0.0.1:3000/api/health
```

Приложение работает от пользователя с UID 10001, база находится в `/var/lib/apex/leads.sqlite3`. Порт опубликован на `127.0.0.1`. Для смены внешнего порта задайте `PORT` в `.env`. Команда `docker compose down` останавливает сервис и сохраняет том `leads`.

<a id="architecture"></a>

## Архитектура

```mermaid
flowchart LR
    W["Web · HTML / CSS / JS"] --> H{"GET /api/health"}
    H -->|"Нет API или ключа"| D["Локальный JS"]
    D --> S["localStorage"]
    H -->|"live"| A["aiohttp · POST /api/chat"]
    T["Telegram · aiogram 3"] --> C["Consultant · память 10 сообщений"]
    A --> C
    C --> R["BM25 · knowledge_base.json"]
    R --> M["OpenAI SDK · Chat Completions"]
    M --> F["Валидация tool calls"]
    F --> K["calculate_car_cost"]
    K -->|"tool result"| M
    F -->|"с подтверждением"| L["create_lead"]
    L --> B[("SQLite")]
    B --> N["Telegram менеджера"]
    A -->|"NDJSON · sources / tool / delta / done"| X["Рентген ИИ"]
    D --> X
```

| Путь | Назначение |
| --- | --- |
| `bot/server.py` | Статические маршруты, API, запуск polling, лимит запросов |
| `bot/assistant.py` | Системный промпт, короткая память, вызовы SDK и инструментов |
| `bot/knowledge.py`, `data/knowledge_base.json` | Индекс BM25, синонимы, каталог, FAQ и тарифы |
| `bot/tools.py` | Денежные расчёты, нормализация, SQLite, уведомление |
| `bot/telegram.py` | Меню, FSM заявки, подтверждение, голосовые вопросы |
| `web/app.js`, `web/demo.js`, `web/knowledge.js` | Чат, поток событий, локальный поиск и калькулятор, копия базы |
| `web/sandbox.js`, `web/inspector.js` | Локальные правки базы, теги источников, смета, мини-CRM и экспорт |
| `scripts/`, `tests/` | Экспорт статики и автоматические проверки |

### Что означает процент у источника

В каталоге 12 учебных лотов. Из Японии представлены Honda Fit и Vezel, Toyota Raize, RAV4 и Corolla Fielder, Nissan Note, Subaru Forester и Mazda CX-5. Из Кореи — Hyundai Kona и Tucson, Kia Seltos и K5. Для каждого указаны кузов, руль, привод, тип топлива и примерная оценка состояния.

Поиск сводит синонимы к общим признакам. Например, `4WD`, `AWD` и «полный привод» приводят к одной выборке. BM25 учитывает частоту термина, его редкость в базе и длину документа. Названия моделей и характеристики получают дополнительный вес. В ответ попадают до четырёх источников с совпавшими словами `matched_terms`. Поле `score` переводит вес в шкалу 0–100 по формуле `floor(100 × вес / (вес + 2))`. Это оценка совпадения с запросом. Достоверность сведений в источнике она не измеряет.

### Как получается оценка стоимости

```text
Цена в ₽ = округление(цена в JPY или KRW × курс)
До Владивостока ≈ цена в ₽ + пошлина + фрахт + брокер + комиссия
```

Для машин младше трёх лет используется максимум из доли цены и минимальной ставки за см³. Для возраста 3–5 лет и старше 5 лет берутся разные ставки за см³. Возраст — разница между текущим годом UTC и годом выпуска. Пример для Honda Fit в возрасте пяти лет при цене 860 000 JPY и объёме 1 317 см³ приведён в таблице.

| Машина | Пошлина | Фрахт | Брокер | Комиссия | Итого |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 481 600 ₽ | 223 890 ₽ | 95 000 ₽ | 45 000 ₽ | 70 000 ₽ | **915 490 ₽** |

Модель рассчитана на учебные примеры с ДВС. Для реальной сделки отдельно проверяют утильсбор, сертификацию, хранение, логистику по РФ, мощность, точную дату выпуска, правовой режим ввоза и ограничения экспорта.

После изменения `data/knowledge_base.json` проверьте числа в текстах FAQ и пересоберите статические файлы. Сохраните оба результата в Git. Чтобы обновить индекс сервера, перезапустите процесс.

```bash
python scripts/export_demo.py   # web/knowledge.js
python scripts/standalone.py    # dist/apex-auto-ai.html
```

<a id="api"></a>

## HTTP API

- `GET /api/health` — `mode` (`demo` или `live`) и признак настройки `manager`. Сетевых вызовов провайдера нет.
- `POST /api/chat` — JSON с `message` до 1600 символов. Сессия привязана к HttpOnly cookie. Для нового диалога передайте `new_session: true`. Без серверного ключа маршрут отвечает `503` с `mode: demo`, локальную обработку выполняет браузер.
- Стандартный ответ содержит `answer`, `sources`, `tools`, `usage`, `cost_rub`, `elapsed_ms`, `mode`. Для потока событий добавьте `Accept: application/x-ndjson`. Каждая строка — отдельный JSON-объект.
- Для подтверждённой заявки передаются `consent: true` и объект `lead` с полями `name`, `phone`, `car_request`, `budget` (целое число рублей). Принимаются российские номера.

| Событие | Действие клиента |
| --- | --- |
| `sources` | Показать найденные фрагменты, проценты и теги |
| `tool` | Показать параметры и результат вызова |
| `delta` | Добавить `text` к черновику, например `{"type":"delta","text":"По расчёту "}` |
| `done` | Заменить черновик полным `answer` после проверки `checked_answer`, обновить метрики |
| `error` | Прекратить вывод черновика и обработать ошибку |

Доступность промежуточного текста зависит от провайдера. При обрыве потока черновик не попадает в память диалога. В демо текст появляется постепенно без вызова модели.

```bash
curl -sS http://127.0.0.1:3000/api/health
curl -N http://127.0.0.1:3000/api/chat \
  -H 'Content-Type: application/json' -H 'Accept: application/x-ndjson' \
  -d '{"message":"Сколько выйдет Honda Fit 2021?"}'
```

### Проверки

```bash
python -m unittest discover -s tests -v
# Дополнительно, для браузерного теста
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
python tests/browser_v2.py -v
```

GitHub Actions запускает `unittest` при каждом push и pull request на Python 3.11 и 3.12. Node.js нужен для сравнения Python и JavaScript на 292 расчётах и 28 поисковых запросах. Без Node.js эти две проверки пропускаются.

Тесты проверяют официальный SDK через локальный HTTP-сервер, потоковые ответы, вызовы функций, память, разделение сессий, SQLite, подтверждение заявок и отказ при подмене полей. Для Telegram и распознавания речи используются имитации внешних сервисов. Браузерные проверки в Chromium охватывают шесть размеров экрана, автономный HTML, iframe, песочницу, экспорт CRM и переход в демо. Внешние ключи не нужны.

### Границы демо

Для публичного портфолио достаточно **только каталога `web/`**. Не публикуйте корень проекта как статический сайт. Живой сервер передаёт вопросы внешнему ИИ. По умолчанию файлы БД хранятся локально в `data/leads.sqlite3`, изменить путь можно через `DB_PATH`. История чата живёт в памяти процесса с часом неактивности. Подбор контекста и проверки чисел снижают риск выдуманных ответов, но не гарантируют их полную точность.

Перед реальным приёмом заявок настройте HTTPS, контроль доступа, лимиты расходов и защиту от спама, политику согласия и удаления данных, защищённое хранение и мониторинг недоставленных заявок. Встроенный веб-лимит — 20 запросов за 60 секунд на IP процесса. Для нескольких серверов нужны общее хранилище сессий, централизованные лимиты и отдельный процесс polling.

---

<a id="english"></a>

## English

**APEX AUTO AI** is a Russian-language portfolio demo for importing used cars from Japan and South Korea to Vladivostok. The split view shows BM25 scores, matched terms, tool calls, an itemized estimate, response time and estimated token cost.

- **Static** — serve `web/` with `python3 -m http.server 3000 --directory web` or open `dist/apex-auto-ai.html` offline. Embed the demo at `/demo/auto/?embed=1&mode=demo` to hide the header and skip API calls.
- **Live RAG Sandbox** — choose «Настроить БЗ» to add an FAQ or vehicle to the 12-car catalog, adjust rates and try the same question again. Edits and demo leads stay in browser storage. JSON and CSV exports include full phone numbers.
- **Live** — create a Python 3.11+ environment, install `requirements.txt`, copy `.env.example` to `.env`, set a [Groq](https://console.groq.com/keys) key and run `python -m bot`. For [OpenRouter](https://openrouter.ai/settings/keys), set its API key, `OPENAI_BASE_URL=https://openrouter.ai/api/v1` and a tool-capable `OPENAI_MODEL`. Free tiers and models may change.
- **Docker** — run `docker compose up --build -d --wait` with Compose 2.24+. Open `http://127.0.0.1:3000`. Set `ALLOWED_FRAME_ANCESTORS` to trusted origins when embedding the server on another site. NDJSON clients should replace provisional `delta` text with the validated `done.answer`.
- **Telegram** — supply `TELEGRAM_BOT_TOKEN` and `MANAGER_CHAT_ID`. Use `/lead` for step-by-step intake with contact sharing and inline confirmation. SQLite stores confirmed leads before notification. Voice questions use the provider’s Whisper endpoint with `OPENAI_STT_MODEL`, defaulting to `whisper-large-v3-turbo`. Maximum recording length is 60 seconds and maximum size is 10 MiB.
- **Tests** — `python -m unittest discover -s tests -v` uses local fixtures and the official SDK. Node.js enables parity checks for pricing and search. Run `python tests/browser_smoke.py` and `python tests/browser_v2.py` with Playwright and Chromium.

All offers, exchange rates and contractual terms are fictional. Use dummy data. The estimate excludes recycling fees, certification, storage and domestic delivery. Deploy only the static assets for a public portfolio unless the server has appropriate access, privacy and spending controls.

[MIT](LICENSE) · [Manrope / SIL Open Font License](web/assets/Manrope-LICENSE.txt)
