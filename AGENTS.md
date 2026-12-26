# Правила работы с монорепозиторием (для AI-агентов)

Единственные источники истины по проекту:
- **Обзор архитектуры и карта директорий:** [README.md](./README.md)
- **Инструкция локального запуска и стенда:** [QUICKSTART.md](./QUICKSTART.md)
- **Утверждённый REST API-контракт (`/api/chat`, `/api/reindex`, `/api/stats`):** [API_CONTRACT.md](./API_CONTRACT.md)
- **Стек, план по дням и роли:** [PLAN.md](./PLAN.md) и `plan/`

## Технические соглашения проекта
1. **Стек запуска:** фронтенд управляется через `npm` (`vitepress dev docs` на `:5173` для разработки стилей; `vitepress build docs` + `vitepress preview docs --host --port 8080` для стенда), Python-сервисы и скрипты — через `uv` (`uv sync --directory backend --locked`, `uv run --directory backend --locked ...`).
2. **Единый HTTP-контракт чата:** Vue-виджет в `docs/.vitepress/theme/components/` обращается по HTTP к `${VITE_API_URL}/api/chat` (`http://localhost:8000/api/chat`). Основной RAG-бэкенд реализован в `backend/` (подключён в `scripts/start_stand.sh`); `mock-backend/` остаётся доступен для автономной разработки UI без загрузки модели эмбеддингов и API-ключа.
3. **Правило URL и парсинга статей:** все статьи хранятся в `docs/<section>/<slug>.md` (URL: `/<section>/<slug>`). И `mock-backend/`, и `backend/` при вызове `POST /api/reindex` сканируют `docs/**/*.md`, игнорируя `docs/.vitepress/**`, `docs/public/**` и главную `docs/index.md`.
4. **Автообновление контента и стенд (`scripts/start_stand.sh`, `scripts/git_sync.sh`):** синхронизация работает по модели периодического опроса (`git fetch origin "$SYNC_BRANCH"` → `git pull --ff-only` → атомарный `npm run docs:build` + перезапуск `vitepress preview` → `POST http://127.0.0.1:$API_PORT/api/reindex`). Автономная проверка поллинга — `bash scripts/test_git_sync.sh`.
5. **Бэкенд и тесты (`backend/`):** локальные эмбеддинги `intfloat/multilingual-e5-small` (`fastembed`, кэш `backend/.cache/fastembed/`) и локальный Qdrant (`backend/qdrant_data/`). Генерация работает через OpenAI-compatible Chat Completions API; `OPENAI_API_KEY`, `OPENAI_BASE_URL` и `OPENAI_MODEL` задаются только на сервере в `backend/.env` (шаблон — `backend/.env.example`) или переменных окружения процесса и не передаются во фронтенд (`VITE_*`). При смене провайдера внешний контракт `/api/chat` из [API_CONTRACT.md](./API_CONTRACT.md) сохраняется неизменным. Проверка бэкенда: `uv run --directory backend --locked pytest -q` (вызовы Chat Completions, маршрутизация `base_url` и ошибки провайдера проверяются через подмену транспорта `httpx2.MockTransport` без реальных обращений к LLM).
