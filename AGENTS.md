# Правила работы с монорепозиторием (для AI-агентов)

Единственные источники истины по проекту:
- **Обзор архитектуры и карта директорий:** [README.md](./README.md)
- **Утверждённый REST API-контракт (`/api/chat`, `/api/reindex`, `/api/stats`):** [API_CONTRACT.md](./API_CONTRACT.md)
- **Стек, план по дням и роли:** [PLAN.md](./PLAN.md) и `plan/`

## Технические соглашения проекта
1. **Стек запуска:** фронтенд управляется через `npm` (`vitepress dev docs` на `:5173` для разработки стилей; `vitepress build docs` + `vitepress preview docs --host --port 8080` для стенда), Python-сервисы и скрипты — через `uv` (`uv sync`, `uv run`).
2. **Единый HTTP-контракт чата:** Vue-виджет в `docs/.vitepress/theme/components/` обращается по HTTP к `${VITE_API_URL}/api/chat` (`http://localhost:8000/api/chat`). На этапе параллельной разработки на порту `8000` работает `mock-backend/`, затем — основной `backend/`.
3. **Правило URL и парсинга статей:** все статьи хранятся в `docs/<section>/<slug>.md` (URL: `/<section>/<slug>`). И `mock-backend/`, и `backend/` при вызове `POST /api/reindex` сканируют `docs/**/*.md`, игнорируя `docs/.vitepress/**`, `docs/public/**` и главную `docs/index.md`.
4. **Автообновление контента (`scripts/git_sync.sh`):** синхронизация работает по модели периодического опроса (`git fetch origin main` → `git pull` → `npm run docs:build` → `POST http://localhost:8000/api/reindex`).
