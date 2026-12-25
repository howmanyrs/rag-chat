#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/git_sync.sh"

prepare_sync
python3 - "$API_PORT" <<'PY'
import socket
import sys

for port in (int(sys.argv[1]), 8080):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            sys.exit(f"[stand] Порт {port} недоступен: {exc}")
PY
backend_pid=
services_running() {
    kill -0 "$backend_pid" 2>/dev/null && kill -0 "$preview_pid" 2>/dev/null
}

cleanup() {
    for pid in "$preview_pid" "$backend_pid"; do
        if [[ -n $pid ]]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

build_site "$(git rev-parse HEAD)"
export DOCS_DIR="$PWD/docs"
uv run --directory backend --locked uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT" 9>&- &
backend_pid=$!
start_preview

until curl --noproxy '*' -fsS --max-time 3 "$api/api/stats" >/dev/null 2>&1 &&
    curl --noproxy '*' -fsS --max-time 3 http://127.0.0.1:8080/ >/dev/null 2>&1; do
    services_running || exit 1
    sleep 1
done
echo "[stand] http://localhost:8080 · API $api"
poll
