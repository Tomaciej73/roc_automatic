#!/bin/bash
# A disposable Compose project with no accounts, separate storage and no game traffic.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
image=${1:-rocbot:$(cat VERSION)}
[[ $image =~ ^rocbot:[A-Za-z0-9_.-]+$ ]] || exit 2
work=$(mktemp -d "$PWD/.smoke.XXXXXX")
cleanup() {
    if [[ -f $work/var/log/roc.log ]]; then tail -10 "$work/var/log/roc.log"; fi
    if [[ -f $work/.env ]]; then (cd "$work" && docker compose -p "rocsmoke$$" down --timeout 15) || :; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
mkdir -p "$work"/{var/data,var/log,scripts,secrets}
cp scripts/{roc,env.sh} "$work/scripts/"
cp compose.yaml "$work/"
cp ACC.example.ini "$work/ACC.ini"
echo '{}' > "$work/secrets/passwords.json"
uid=$(id -u)
gid=$(id -g)
if docker info --format '{{json .SecurityOptions}}' | grep -q rootless; then
    read -r uid gid < <(docker run --rm --user 0:0 -v "$work:/probe:ro" "$image" stat -c "%u %g" /probe)
fi
sed -e "s/^ROC_UID=.*/ROC_UID=$uid/" -e "s/^ROC_GID=.*/ROC_GID=$gid/" \
    -e "s/^ROC_VERSION=.*/ROC_VERSION=${image#*:}/" -e "s/^COMPOSE_PROJECT_NAME=.*/COMPOSE_PROJECT_NAME=rocsmoke$$/" \
    -e 's|^ROC_LOG_DIR=.*|ROC_LOG_DIR=./var/log|' -e 's|^ROC_DATA_DIR=.*|ROC_DATA_DIR=./var/data|' \
    -e 's|^ROC_CONFIG=.*|ROC_CONFIG=./ACC.ini|' -e 's|^ROC_SECRETS=.*|ROC_SECRETS=./secrets/passwords.json|' .env > "$work/.env"
cd "$work"
unset COMPOSE_PROJECT_NAME ROC_LOG_DIR ROC_DATA_DIR ROC_CONFIG ROC_SECRETS ROC_VERSION ROC_UID ROC_GID ROC_BOOT ROC_MOUNT
service=./scripts/roc
expect_stopped() {
    local rc=0
    "$service" status || rc=$?
    [[ $rc == 3 ]]
}
expect_stopped
"$service" start
"$service" status
cid=$(docker compose ps -q roc)
"$service" start
[[ $(docker compose ps -q roc) == "$cid" ]]
[[ $(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$cid") == unless-stopped ]]
db=var/data/roc.sqlite3
[[ -s $db ]]
inode=$(stat -c %i "$db")
# Invalidate only the disposable config, preserving its bind-mounted inode.
echo 'malformed' > ACC.ini
docker restart "$cid" >/dev/null
for ((i=0;i<30;i++)); do
    if (( $(docker inspect -f '{{.RestartCount}}' "$cid") > 0 )); then break; fi
    sleep 1
done
(( $(docker inspect -f '{{.RestartCount}}' "$cid") > 0 ))
grep -q 'CRITICAL' var/log/roc.log
if "$service" status; then exit 1; fi
cat ../ACC.example.ini > ACC.ini
for ((i=0;i<40;i++)); do
    if "$service" status >/dev/null; then break; fi
    sleep 1
done
"$service" status
"$service" restart
[[ $inode == "$(stat -c %i "$db")" ]]
[[ $(docker compose ps -q roc) != "$cid" ]]
rc=0
timeout 2 "$service" logs > dump || rc=$?
[[ $rc == 124 ]]
grep -q 'operation=startup result=ready' dump
"$service" stop
expect_stopped
ROC_BOOT=1 "$service" start
expect_stopped
"$service" stop
[[ $(grep -c 'operation=shutdown result=stopped' var/log/roc.log) -ge 3 ]]
echo "Compose / init.d OK"
