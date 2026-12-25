#!/usr/bin/env bash
# Offline integration test with a local origin and controlled build/API failures.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export GIT_AUTHOR_NAME=Test GIT_AUTHOR_EMAIL=test@example.org
export GIT_COMMITTER_NAME=Test GIT_COMMITTER_EMAIL=test@example.org
git init -q -b main "$tmp/author"
mkdir -p "$tmp/author/docs/.vitepress" "$tmp/author/scripts"
cp "$(dirname "$0")/git_sync.sh" "$tmp/author/scripts/"
echo 'docs/.vitepress/' > "$tmp/author/.gitignore"
echo '# Главная' > "$tmp/author/docs/index.md"
git -C "$tmp/author" add .
git -C "$tmp/author" commit -qm init
git clone -q "$tmp/author" "$tmp/stand"
source "$tmp/stand/scripts/git_sync.sh"

npm() {
    [[ $1 == run && $2 == docs:build && $4 == --outDir ]] || return 1
    echo build >> "$tmp/builds"
    mkdir -p "$5"
    cp docs/index.md "$5/index.html"
    echo 404 > "$5/404.html"
    [[ ! -e docs/broken.md ]]
}

curl() {
    [[ ${!#} == "$api/api/reindex" ]] || return 1
    echo reindex >> "$tmp/requests"
    [[ ! -f $tmp/api-down ]] || return 22
    echo '{"status":"ok"}'
}

prepare_sync
sync_once
sync_once
[[ $(wc -l < "$tmp/builds") == 1 && $(wc -l < "$tmp/requests") == 1 ]]

echo '# Ошибка' > "$tmp/author/docs/broken.md"
git -C "$tmp/author" add docs
git -C "$tmp/author" commit -qm broken
if sync_once; then exit 1; fi
[[ $(<"$dist/index.html") == '# Главная' && $(wc -l < "$tmp/requests") == 1 ]]

git -C "$tmp/author" rm -q docs/broken.md
echo '# Обновление' > "$tmp/author/docs/index.md"
git -C "$tmp/author" commit -qam fix
touch "$tmp/api-down"
if sync_once; then exit 1; fi
[[ $(<"$dist/index.html") == '# Обновление' ]]
unlink "$tmp/api-down"
sync_once
[[ $(wc -l < "$tmp/builds") == 3 && $(wc -l < "$tmp/requests") == 3 ]]
[[ $(<"$state/indexed") == "$(git rev-parse HEAD)" ]]

echo '# Моя правка' > docs/index.md
git -C "$tmp/author" commit -qm next --allow-empty
if sync_once; then exit 1; fi
[[ $(<docs/index.md) == '# Моя правка' && $(wc -l < "$tmp/builds") == 3 ]]
echo "git_sync OK"
