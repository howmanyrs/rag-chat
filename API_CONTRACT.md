# API-контракт: Frontend ↔ Backend (`:8000`)

Единый HTTP REST JSON-контракт между Vue-виджетом чата (`docs/.vitepress/theme/components/AiAssistantWidget.vue`), скриптом автообновления (`scripts/git_sync.sh`) и бэкендом (сначала `mock-backend/`, затем основной RAG-сервис `backend/`).

> **Транспорт:** обычные синхронные HTTP REST запросы (`fetch` / `curl`, `Content-Type: application/json`), без WebSockets и SSE.

---

## Общие правила

- **Базовый URL по умолчанию:** `http://localhost:8000`
  - На фронтенде задаётся через переменную окружения `VITE_API_URL` (fallback: `http://localhost:8000`).
- **CORS:** бэкенд обязан разрешать запросы со следующих origins:
  - `http://localhost:5173`, `http://127.0.0.1:5173` (`npm run docs:dev`)
  - `http://localhost:8080`, `http://127.0.0.1:8080` (`npm run docs:preview`)
  - Методы: `GET`, `POST`, `OPTIONS`; заголовки: `Content-Type` (или `*`).
- **Формат ошибок:** стандартный JSON FastAPI:
  ```json
  {
    "detail": "Человекочитаемое описание ошибки"
  }
  ```
- **Правило сканирования статей:** `POST /api/reindex` сканирует `docs/**/*.md`, игнорируя служебные пути:
  - `docs/.vitepress/**`
  - `docs/public/**`
  - `docs/index.md` (главная лендинг-страница)
- **Правило URL и якорей VitePress:**
  - `docs/<section>/<slug>.md` → `/<section>/<slug>` (относительный путь без домена и без `.md`, т.к. включён `cleanUrls: true`).
  - `docs/<slug>.md` → `/<slug>`.
  - Якорь заголовка (`#anchor`) необязателен, но приветствуется для точного перехода к секции. В VitePress используется алгоритм `slugify` из `@mdit-vue/shared`:
    1. Unicode `NFKD` + удаление комбинируемых диакритиков `[\u0300-\u036F]` (поэтому `й` → `и`, `ё` → `е`).
    2. Замена пробелов и пунктуации на `-`, схлопывание `--` → `-`, удаление крайних `-`.
    3. Если строка начинается с цифры, в начало добавляется `_` (`### 1. Подготовка...` → `#_1-подготовка-...`).
    4. Перевод в нижний регистр.
    Эталонная Python-реализация есть в [mock-backend/main.py](./mock-backend/main.py) (`vitepress_slugify`).

---

## 1. `POST /api/chat`

Отправляет вопрос пользователя и возвращает ответ строго на основе базы знаний со списком страниц-источников.

### Запрос (`application/json`)

```json
{
  "question": "Как работает чанкинг в RAG?",
  "history": [
    {
      "role": "user",
      "content": "Что такое RAG?"
    },
    {
      "role": "assistant",
      "content": "Поисково-дополненная генерация (RAG) — это метод повышения точности ответов LLM за счёт поиска во внешней базе знаний."
    }
  ]
}
```

| Поле | Тип | Обязательно | Описание |
| :--- | :--- | :---: | :--- |
| `question` | `string` | Да | Текст вопроса (после `trim` непустой, до 2000 символов). |
| `history` | `ChatHistoryItem[]` | Нет | Предыдущие сообщения диалога (`role`: `"user" \| "assistant"`, `content`: `string`). По умолчанию `[]`. Бэкенд **может игнорировать** `history` на первом этапе или учитывать последние реплики для уточняющих вопросов. |

### Ответ `200 OK` (`application/json`)

**Кейс 1 — данные найдены в базе знаний (`has_context: true`):**
```json
{
  "answer": "В RAG длинные статьи разбиваются на смысловые фрагменты (**chunks**) размером обычно **200–600 токенов** с небольшим перекрытием (**overlap**), чтобы не терять контекст на границах абзацев.",
  "has_context": true,
  "sources": [
    {
      "title": "Поисково-дополненная генерация (RAG)",
      "section": "1. Подготовка и индексация документов",
      "url": "/ai/rag#_1-подготовка-и-индексация-документов",
      "score": 0.87
    }
  ]
}
```

**Кейс 2 — ответа нет в базе знаний (`has_context: false`):**
```json
{
  "answer": "В базе знаний нет информации по этому вопросу. Попробуйте переформулировать запрос или выбрать тему из разделов сайта.",
  "has_context": false,
  "sources": []
}
```

| Поле | Тип | Обязательно | Описание |
| :--- | :--- | :---: | :--- |
| `answer` | `string` | Да | Текст ответа. Фронтенд поддерживает обычный текст и базовый Markdown (`**жирный**`, `*курсив*`, `` `код` ``, списки, абзацы). |
| `has_context` | `boolean` | Да | `true`, если ответ опирается на базу знаний; `false`, если релевантного контекста нет (UI выделяет такой ответ отдельно). |
| `sources` | `SourceItem[]` | Да | Список источников (может быть `[]` при `has_context: false`). Рекомендуется дедуплицировать по `url`. |
| `sources[].title` | `string` | Да | Заголовок статьи (из frontmatter `title` или `# H1`). |
| `sources[].url` | `string` | Да | Внутренний путь VitePress (`/ai/rag` или `/ai/rag#якорь`). |
| `sources[].section` | `string \| null` | Нет | Название подзаголовка (`##` / `###`), из которого взят фрагмент. |
| `sources[].score` | `number \| null` | Нет | Оценка релевантности в диапазоне `0.0..1.0` (если доступно). |

### Коды ошибок
- `422 Unprocessable Entity` — пустой `question` или некорректный JSON.
- `500 Internal Server Error` / `503 Service Unavailable` — ошибка на стороне бэкенда или LLM-провайдера.

---

## 2. `POST /api/reindex`

Запускает сканирование `docs/**/*.md` и (инкрементальное) обновление индекса. Вызывается при старте сервера и автоматически из `scripts/git_sync.sh` после `git pull`.

### Запрос
Пустой `POST`-запрос (тело не требуется).

### Ответ `200 OK` (`application/json`)

```json
{
  "status": "ok",
  "updated_files": 1,
  "total_articles": 23,
  "total_chunks": 94
}
```

| Поле | Тип | Обязательно | Описание |
| :--- | :--- | :---: | :--- |
| `status` | `"ok"` | Да | Признак успешного завершения переиндексации. |
| `updated_files` | `integer` | Да | Число добавленных или обновлённых `.md`-файлов в этом запуске. |
| `total_articles` | `integer` | Да | Общее число проиндексированных статей. |
| `total_chunks` | `integer` | Да | Общее число фрагментов (чанков) в индексе. |

---

## 3. `GET /api/stats`

Возвращает состояние индекса и используется фронтендом/демо как healthcheck и индикатор подключённого бэкенда.

### Ответ `200 OK` (`application/json`)

```json
{
  "status": "ok",
  "backend": "mock",
  "total_articles": 3,
  "total_chunks": 12,
  "last_indexed_at": "2026-12-20T06:50:00Z"
}
```

| Поле | Тип | Обязательно | Описание |
| :--- | :--- | :---: | :--- |
| `status` | `"ok" \| "indexing" \| "error"` | Да | Текущее состояние сервиса. |
| `backend` | `"mock" \| "rag"` | Да | Какая реализация запущена на порту `8000` (`mock-backend/` или основной `backend/`). |
| `total_articles` | `integer` | Да | Число проиндексированных статей. |
| `total_chunks` | `integer` | Да | Число проиндексированных чанков. |
| `last_indexed_at` | `string \| null` | Нет | Время последней индексации в формате ISO-8601 (UTC) либо `null`. |

---

## Примеры проверки через `curl`

```bash
# 1. Проверка статуса и числа проиндексированных статей
curl -s http://localhost:8000/api/stats | python3 -m json.tool

# 2. Переиндексация docs/
curl -s -X POST http://localhost:8000/api/reindex | python3 -m json.tool

# 3. Вопрос по базе знаний (без history)
curl -s -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question": "Что такое RAG?"}' | python3 -m json.tool

# 4. Вопрос с историей диалога
curl -s -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{
    "question": "А какие метрики близости используются?",
    "history": [
      {"role": "user", "content": "Расскажи про векторные базы данных"},
      {"role": "assistant", "content": "Векторные БД хранят эмбеддинги и выполняют семантический поиск."}
    ]
  }' | python3 -m json.tool
```
