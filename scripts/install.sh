#!/bin/bash
set -euo pipefail
umask 077
(( EUID == 0 )) || { echo "Uruchom instalator z uprawnieniami administratora." >&2; exit 4; }
source_dir=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
project=$(realpath -m "${1-$source_dir}")
[[ $project != / && $project != *$'\n'* ]] || exit 2
if [[ $project != "$source_dir" ]]; then
    mkdir -p "$project"
    cd "$source_dir"
    for file in .env ACC.ini; do
        if [[ -f $file && ! -f $project/$file ]]; then cp -- "$file" "$project/"; fi
    done
    mkdir -p -- "$project/konta"
    for file in konta/*.ini; do
        if [[ ! -e $project/$file ]]; then cp -- "$file" "$project/konta/"; fi
    done
    cp -R -- Dockerfile compose.yaml .dockerignore requirements*.txt .env.example README.md CHANGELOG.md VERSION docs src scripts tests pyproject.toml "$project/"
fi
if [[ ! -f $project/.env ]]; then cp -- "$project/.env.example" "$project/.env"; fi
# shellcheck source=env.sh
source "$project/scripts/env.sh"
[[ $ROC_UID != 0 && $ROC_GID != 0 ]] || { echo "Użyj osobnego użytkownika i grupy usługi." >&2; exit 6; }
for dir in "$ROC_LOG_DIR" "$ROC_DATA_DIR"; do
    [[ $(realpath -m "$dir") != / && $(realpath -m "$dir") != "$project" ]] || { echo "Wskaż osobne katalogi na dane i dzienniki." >&2; exit 6; }
    mkdir -p -- "$dir"
    chown "$ROC_UID:$ROC_GID" "$dir"
    chmod 700 "$dir"
done
if [[ ! -e $ROC_LOG_DIR/roc.log ]]; then
    install -o "$ROC_UID" -g "$ROC_GID" -m 600 /dev/null "$ROC_LOG_DIR/roc.log"
fi
# Starszy układ wskazuje pliki ACC.ini i passwords.json. Nowy wskazuje katalogi.
for item in "$ROC_CONFIG" "$ROC_SECRETS"; do
    if [[ -f $item ]]; then
        chown "root:$ROC_GID" "$item"
        chmod 640 "$item"
    else
        mkdir -p -- "$item"
    fi
done
private_access
echo "Sprawdzam konfigurację Docker Compose."
compose config -q || { echo "Błąd konfiguracji Docker Compose." >&2; exit 6; }
project_version
scripts/release.sh "$(cat VERSION)"
target=/etc/init.d/roc
if [[ ! -d /etc/init.d ]]; then install -d -m 755 /etc/init.d; fi
temp=$(mktemp "$target.XXXXXX")
trap 'rm -f -- "$temp"' EXIT
while IFS= read -r line; do
    if [[ $line == '# INSTALL_ROOT' ]]; then printf 'project=%q\n' "$project"; else echo "$line"; fi
done < scripts/roc > "$temp"
chmod 755 "$temp"
mv -f -- "$temp" "$target"
echo "Rejestruję usługę w systemie."
update-rc.d roc defaults
if [[ -d /run/systemd/system ]]; then
    mkdir -p /etc/systemd/system/roc.service.d
    printf '[Unit]\nRequires=docker.service\nAfter=docker.service\n[Service]\nEnvironment=ROC_BOOT=1\n' > /etc/systemd/system/roc.service.d/docker.conf
    systemctl daemon-reload
fi
echo "Zarejestrowano usługę $target. Po uzupełnieniu konfiguracji w $project wykonaj $target start."
