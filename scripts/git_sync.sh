#!/usr/bin/env bash
# Synchronize a dedicated stand checkout. Also sourced by start_stand.sh.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

export GIT_TERMINAL_PROMPT=0
POLL_INTERVAL=${POLL_INTERVAL:-10}
branch=${SYNC_BRANCH:-main}
API_PORT=${API_PORT:-8000}
api=http://127.0.0.1:$API_PORT
dist=docs/.vitepress/dist
state=$(git rev-parse --git-path rag-stand)
preview_pid=

log() { echo "[git-sync] $*"; }

check_checkout() {
    local current changes
    current=$(git branch --show-current) || return 1
    if [[ $current != "$branch" ]]; then
        log "Для синхронизации нужна локальная ветка $branch. Текущая ветка: $current." >&2
        return 1
    fi
    changes=$(git status --porcelain --untracked-files=no) || return 1
    if [[ -n $changes || -n $(git ls-files --others --exclude-standard -- docs) ]]; then
        log "В рабочей копии есть локальные изменения, синхронизация приостановлена." >&2
        return 1
    fi
}

prepare_sync() {
    if [[ ! $POLL_INTERVAL =~ ^[1-9][0-9]*$ ]]; then
        log "POLL_INTERVAL должен быть целым числом секунд больше нуля."
        return 1
    fi
    if [[ ! $API_PORT =~ ^[1-9][0-9]{0,4}$ || $API_PORT -gt 65535 || $API_PORT == 8080 ]]; then
        log "Выберите для API_PORT порт от 1 до 65535, кроме порта сайта 8080."
        return 1
    fi
    export VITE_API_URL="$api"
    git check-ref-format --branch "$branch" >/dev/null
    git remote get-url origin >/dev/null
    check_checkout
    mkdir -p "$state"
    exec 9>"$state/lock"
    flock -n 9 || { log "Синхронизация уже запущена."; return 1; }
}

build_site() (
    local stage
    mkdir -p docs/.vitepress || exit 1
    stage=$(mktemp -d docs/.vitepress/.build-XXXXXX) || exit 1
    trap 'rm -rf -- "$stage"' EXIT
    if ! npm run docs:build -- --outDir "$PWD/$stage/site" ||
        [[ ! -s $stage/site/index.html || ! -s $stage/site/404.html ]]; then
        log "Ошибка сборки $1. Сохранена предыдущая версия сайта." >&2
        exit 1
    fi
    if [[ -d $dist ]]; then
        mv "$dist" "$stage/previous" || exit 1
    fi
    if ! mv "$stage/site" "$dist"; then
        if [[ -d $stage/previous ]]; then
            mv "$stage/previous" "$dist" || trap - EXIT
        fi
        exit 1
    fi
    echo "$1" > "$state/built" || exit 1
    log "$1 → vitepress build (OK)"
)

start_preview() {
    # VitePress 1.x caches available routes when preview starts.
    if [[ -n $preview_pid ]]; then
        kill "$preview_pid" 2>/dev/null || true
        wait "$preview_pid" 2>/dev/null || true
    fi
    node_modules/.bin/vitepress preview docs --host --port 8080 9>&- &
    preview_pid=$!
}

sync_once() {
    local head remote result
    check_checkout || return 1
    head=$(git rev-parse HEAD) || return 1
    if git fetch --quiet origin "$branch"; then
        remote=$(git rev-parse FETCH_HEAD) || return 1
    else
        # Retry local work during an outage only for a known remote revision.
        remote=$(git rev-parse --verify "refs/remotes/origin/$branch") || return 1
        [[ $head == "$remote" ]] || return 1
    fi
    if [[ $head != "$remote" ]]; then
        if ! git merge-base --is-ancestor "$head" "$remote"; then
            log "Локальная ветка опережает origin/$branch или разошлась с ней. Проверьте историю." >&2
            return 1
        fi
        log "Новый коммит $remote → git pull"
        git pull --ff-only origin "$branch" || return 1
        head=$(git rev-parse HEAD) || return 1
    fi

    # A successful pull may precede a failed build or a temporarily unavailable API.
    if [[ ! -f $state/built || $(<"$state/built") != "$head" || ! -s $dist/index.html ]]; then
        build_site "$head" || return 1
        if [[ -n $preview_pid ]]; then start_preview; fi
    fi
    if [[ ! -f $state/indexed || $(<"$state/indexed") != "$head" ]]; then
        result=$(curl --noproxy '*' -fsS --max-time 120 -X POST "$api/api/reindex") || return 1
        if ! python3 -c 'import json, sys; sys.exit(json.load(sys.stdin).get("status") != "ok")' <<<"$result"; then
            log "API не подтвердил переиндексацию." >&2
            return 1
        fi
        echo "$head" > "$state/indexed" || return 1
        log "$head → /api/reindex (OK) $result"
    fi
}

poll() {
    log "Проверяю origin/$branch каждые $POLL_INTERVAL с"
    while true; do
        if [[ -n $preview_pid ]] && ! services_running; then
            log "Один из процессов стенда завершился." >&2
            return 1
        fi
        sync_once || log "Повтор через $POLL_INTERVAL с" >&2
        sleep "$POLL_INTERVAL"
    done
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    prepare_sync
    poll
fi
