<div align="center">

<img src="web/assets/apex.svg" width="72" alt="APEX">

# APEX AUTO AI

**AI-консультант по привозу авто из Японии и Южной Кореи во Владивосток**

*An AI import assistant with a live view of retrieval, tool calls and sales leads.*

[Демо за минуту](#demo) · [Запуск с ключом](#start) · [Архитектура](#architecture) · [API](#api) · [English](#english)

`Python 3.11+` · `aiogram 3` · `aiohttp` · `OpenAI SDK` · `SQLite` · `Vanilla JS`

</div>

![APEX AUTO AI — слева чат, справа панель «Рентген ИИ»](docs/preview.png)

<a id="demo"></a>

## Покажите проект за минуту

Откройте **[web/index.html](web/index.html)** из скачанного проекта или разместите содержимое `web/` на статическом хостинге. Сборка, API-ключ и внешний CDN для этого не нужны. Для гарантированного доступа к локальному хранилищу используйте HTTP — некоторые браузеры ограничивают его в режиме `file://`.

```bash
python3 -m http.server 3000 --directory web
```

В браузере откройте `http://127.0.0.1:3000`. Для передачи одним файлом выполните `python3 scripts/standalone.py`. Получится автономный `dist/apex-auto-ai.html` со встроенными ресурсами и принудительно локальным режимом.

| Что спросить | Что покажет «Рентген ИИ» |
| --- | --- |
| Сколько выйдет Honda Fit 2021? | Пример аукционного лота, параметры функции и итог в рублях |
| А если 2022 год? | Повторный расчёт с изменённым годом |
| Какие гарантии и договор? | Два найденных фрагмента с условиями сделки |
| Подобрать кроссовер до 2 млн | Оценки Toyota Raize и Hyundai Kona |
| Оставить заявку | Форму подтверждения, статус записи и карточку с маской телефона |

На телефоне откройте вкладку **«Под капотом»**. Нажатие на строку раскрывает источник или аргументы функции. Счётчик времени измеряет длительность ответа, включая задержки интерфейса в демо. Волна — анимация состояния. Панель показывает наблюдаемые события приложения.

> **Демонстрационные данные.** APEX AUTO — вымышленный бренд. Цены, договор, комиссии, курсы и примеры лотов учебные. Используйте тестовые контакты. Смета не является офертой или официальным таможенным расчётом.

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

**2. Настройте провайдера.** Получите ключ в [Groq Console](https://console.groq.com/keys) и впишите его в `OPENAI_API_KEY` внутри `.env`. В примере уже выбраны Groq и модель Llama. Для [OpenRouter](https://openrouter.ai/settings/keys) задайте его ключ, адрес и ID доступной [бесплатной модели с tools](https://openrouter.ai/models?max_price=0&supported_parameters=tools).

| Провайдер | `OPENAI_BASE_URL` | `OPENAI_MODEL` |
| --- | --- | --- |
| Groq | `https://api.groq.com/openai/v1` | `llama-3.3-70b-versatile` |
| OpenRouter | `https://openrouter.ai/api/v1` | ID модели с поддержкой tools, например `openai/gpt-oss-120b:free`, если доступна |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai/` | Например `gemini-2.5-flash` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |
| GigaChat | URL доверенного OpenAI-совместимого шлюза | Алиас модели, настроенный в шлюзе |

Шлюз для GigaChat должен сам обслуживать OAuth, сертификаты и преобразование `tools` / `tool_choice`. Нативный GigaChat API может использовать другой формат. Для всех провайдеров нужны вызов конкретной функции по имени и приём сообщений с ролью `tool`. Не отправляйте ключ одного провайдера на адрес другого. В облачной среде разрешите домен выбранного API и привяжите ключ к нему.

**3. Запустите веб-чат и, по желанию, бота.**

```bash
python -m bot
```

Откройте `http://127.0.0.1:3000`. На панели сверху появится «Онлайн · ИИ». Этот статус означает, что на сервере настроен ключ. Работоспособность провайдера проверяется первым вопросом. Если ключа нет, веб-страница автоматически запустит симулятор. При сбое обычного запроса интерфейс явно отметит переход в демо. После восстановления сервера перезагрузите страницу. При неопределённом результате отправки заявки клиент не дублирует данные локально.

Для разового перехода с Groq на OpenAI в Bash, если отдельный ключ OpenAI уже задан в переменной `OPENAI_DIRECT_KEY`, выполните одну команду вместо обычного запуска.

```bash
OPENAI_API_KEY="${OPENAI_DIRECT_KEY:?Set OPENAI_DIRECT_KEY}" OPENAI_BASE_URL=https://api.openai.com/v1 OPENAI_MODEL=gpt-4o-mini INPUT_RUB_PER_MILLION='' OUTPUT_RUB_PER_MILLION='' python -m bot
```

Значения окружения имеют приоритет над `.env`. Укажите цены ввода и вывода за миллион токенов в рублях в `INPUT_RUB_PER_MILLION` и `OUTPUT_RUB_PER_MILLION`. В примере оба равны нулю для бесплатной квоты. Если тариф неизвестен, очистите оба значения. Тогда в панели будет «н/д». Для расчёта суммируются токены всех завершений одного запроса. Биллинг провайдера может отличаться.

### Telegram и SQLite

1. Создайте бота через [@BotFather](https://t.me/BotFather). Добавьте `TELEGRAM_BOT_TOKEN` в закрытые настройки процесса или локальный `.env`. Для polling нужен также ключ LLM.
2. Менеджер должен запустить бота в личке или добавить его в группу. Укажите числовой `MANAGER_CHAT_ID`, в том числе отрицательный ID для группы. Перезапустите `python -m bot`. Используйте один экземпляр polling на токен.
3. В личном чате с ботом отправьте `/start`, затем задайте вопрос. Для заявки используйте `/lead Тест | +70000000000 | Honda Fit | 1200000`. Только команда `/confirm` в течение 10 минут разрешает передачу данных. Команда `/cancel` удаляет черновик.

В веб-чате аналогичное подтверждение происходит в форме. Модель получает подтверждённые поля, сервер проверяет их точное совпадение после нормализации, затем создаёт запись. Без настроенного менеджера заявка остаётся в SQLite со статусом `disabled`. При ошибке отправки статус — `unconfirmed`, при принятии сообщения Telegram — `sent`. Одинаковая заявка в пределах суток UTC сохраняется один раз. В локальном режиме данные остаются в `localStorage` под ключом `apex.leads.v1`. Кнопка режима в шапке открывает удаление локальных заявок.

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
    C --> R["Поиск по knowledge_base.json"]
    R --> M["OpenAI SDK · Chat Completions"]
    M --> F["Валидация tool calls"]
    F --> K["calculate_car_cost"]
    K -->|"tool result"| M
    F -->|"с подтверждением"| L["create_lead"]
    L --> B[("SQLite")]
    B --> N["Telegram менеджера"]
    A -->|"NDJSON"| X["Рентген ИИ"]
    D --> X
```

| Путь | Назначение |
| --- | --- |
| `bot/server.py` | Статические маршруты, API, запуск polling, лимит запросов |
| `bot/assistant.py` | Системный промпт, короткая память, вызовы SDK и инструментов |
| `bot/knowledge.py`, `data/knowledge_base.json` | Поиск по началам слов и фразам, примеры машин, тарифы |
| `bot/tools.py` | Денежные расчёты, нормализация, SQLite, уведомление |
| `bot/telegram.py` | Команды бота, подтверждение и отмена |
| `web/` | Клиент, симулятор, слепок данных, локальные картинки и шрифты |
| `scripts/`, `tests/` | Экспорт статики и автоматические проверки |

### Как получается оценка

```text
Цена в ₽ = округление(цена в JPY или KRW × курс)
До Владивостока ≈ цена в ₽ + пошлина + фрахт + брокер + комиссия
```

Для машин младше трёх лет используется максимум из доли цены и минимальной ставки за см³. Для возраста 3–5 лет и старше 5 лет берутся разные ставки за см³. Возраст — разница между текущим годом UTC и годом выпуска. Пример для Honda Fit в возрасте пяти лет при цене 860 000 JPY и объёме 1 317 см³ приведён в таблице.

| Машина | Пошлина | Фрахт | Брокер | Комиссия | Итого |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 481 600 ₽ | 223 890 ₽ | 95 000 ₽ | 45 000 ₽ | 70 000 ₽ | **915 490 ₽** |

Модель рассчитана на учебные примеры с ДВС. Для реальной сделки отдельно проверяют утильсбор, сертификацию, хранение, логистику по РФ, мощность, точную дату выпуска, правовой режим ввоза и ограничения экспорта.

После изменения `data/knowledge_base.json` выполните `python scripts/export_demo.py` и сохраните обновлённый `web/knowledge.js`. Если меняете числа, обновите и соответствующие тексты FAQ. Статическая копия уже включена в репозиторий. Для обновления серверной базы перезапустите процесс.

<a id="api"></a>

## HTTP API

- `GET /api/health` — `mode` (`demo` или `live`) и признак настройки `manager`. Сетевых вызовов провайдера нет.
- `POST /api/chat` — JSON с `message` до 1600 символов. Сессия привязана к HttpOnly cookie. Для нового диалога передайте `new_session: true`. Без серверного ключа маршрут отвечает `503` с `mode: demo`, локальную обработку выполняет браузер.
- Стандартный ответ содержит `answer`, `sources`, `tools`, `usage`, `cost_rub`, `elapsed_ms`, `mode`. Для потока событий добавьте `Accept: application/x-ndjson`. Типы событий — `sources`, `tool`, `done` и `error`.
- Для подтверждённой заявки передаются `consent: true` и объект `lead` с полями `name`, `phone`, `car_request`, `budget` (целое число рублей). Принимаются российские номера.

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
```

Набор проверяет SDK на локальном HTTP-сервере, передачу результата функции в модель, ограничение истории и разделение сессий, команды aiogram, SQLite, отказ при изменении подтверждённых полей и режим без ключа. Для сравнения калькуляторов на 283 примерах нужен Node.js. Если Node.js отсутствует, этот тест будет отмечен как пропущенный. Браузерный сценарий поднимает статический сервер на свободном порту.

### Границы демо

Для публичного портфолио достаточно **только каталога `web/`**. Не публикуйте корень проекта как статический сайт. Живой сервер передаёт вопросы внешнему ИИ. По умолчанию файлы БД хранятся локально в `data/leads.sqlite3`, изменить путь можно через `DB_PATH`. История чата живёт в памяти процесса с часом неактивности. Подбор контекста и проверки чисел снижают риск выдуманных ответов, но не гарантируют их полную точность.

Перед реальным приёмом заявок настройте HTTPS, контроль доступа, лимиты расходов и защиту от спама, политику согласия и удаления данных, защищённое хранение и мониторинг недоставленных заявок. Встроенный веб-лимит — 20 запросов за 60 секунд на IP процесса. Для нескольких серверов нужны общее хранилище сессий, централизованные лимиты и отдельный процесс polling.

---

<a id="english"></a>

## English

**APEX AUTO AI** is a Russian-language portfolio demo for importing used cars from Japan and South Korea to Vladivostok. The split view displays retrieved documents, validated tool arguments, a lead card, latency and estimated token cost.

- **Static** — serve `web/` with `python3 -m http.server 3000 --directory web` or open `web/index.html`. The local simulator computes real formula results using demo rates. Leads stay in browser storage. Run `python3 scripts/standalone.py` to make a portable offline file.
- **Live** — create a Python 3.11+ environment, install `requirements.txt`, copy `.env.example` to `.env`, set a [Groq](https://console.groq.com/keys) key and run `python -m bot`. For [OpenRouter](https://openrouter.ai/settings/keys), set its API key, `OPENAI_BASE_URL=https://openrouter.ai/api/v1` and a tool-capable `OPENAI_MODEL`. Free tiers and models may change.
- **Telegram** — supply `TELEGRAM_BOT_TOKEN` and `MANAGER_CHAT_ID`. A confirmed lead is stored in SQLite before notification. Use `/lead`, `/confirm` and `/cancel`. The bot and HTTP API share the same retrieval and tool pipeline.
- **Tests** — `python -m unittest discover -s tests -v` uses local fixtures and the official SDK. Node.js enables the cross-runtime parity check. Playwright and Chromium enable `python tests/browser_smoke.py`.

All offers, exchange rates and contractual terms are fictional. Use dummy data. The estimate excludes recycling fees, certification, storage and domestic delivery. Deploy only the static assets for a public portfolio unless the server has appropriate access, privacy and spending controls.

[MIT](LICENSE) · [Manrope / SIL Open Font License](web/assets/Manrope-LICENSE.txt)
