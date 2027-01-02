#!/bin/bash
# Jednorazowy projekt Compose z wyłączonymi kontami i własnym katalogiem danych.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
image=${1-rocbot:$(cat VERSION)}
[[ $image =~ ^rocbot:[A-Za-z0-9_.-]+$ ]] || exit 2
work=$(mktemp -d "$PWD/.smoke.XXXXXX")
rebuilt=
cleanup() {
    if [[ -f $work/var/dziennik-Łódź/roc.log ]]; then tail -10 "$work/var/dziennik-Łódź/roc.log"; fi
    if [[ -f $work/.env ]]; then (cd "$work" && docker compose -p "rocsmoke$$" down --timeout 15 >/dev/null 2>&1) || :; fi
    if [[ -n $rebuilt ]]; then docker image rm "$rebuilt" >/dev/null 2>&1 || :; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
mkdir -p "$work"/{var/data,var/dziennik-Łódź,scripts,secrets,konta}
cp scripts/{roc,env.sh,digest.sh} "$work/scripts/"
cp compose.yaml .dockerignore "$work/"
printf '%s\n' "${image#*:}" > "$work/VERSION"
cp konta/przyklad.example.ini "$work/konta/demo.ini"
echo '{}' > "$work/secrets/demo.json"
uid=$(id -u)
gid=$(id -g)
if docker info --format '{{json .SecurityOptions}}' | grep -q rootless; then
    read -r uid gid < <(docker run --rm --user 0:0 -v "$work:/probe:ro" "$image" stat -c "%u %g" /probe)
fi
sed -e "s/^ROC_UID=.*/ROC_UID=$uid/" -e "s/^ROC_GID=.*/ROC_GID=$gid/" \
    -e "s/^ROC_VERSION=.*/ROC_VERSION=${image#*:}/" -e "s/^COMPOSE_PROJECT_NAME=.*/COMPOSE_PROJECT_NAME=rocsmoke$$/" \
    -e 's|^ROC_LOG_DIR=.*|ROC_LOG_DIR=./var/dziennik-Łódź|' -e 's|^ROC_DATA_DIR=.*|ROC_DATA_DIR=./var/data|' \
    -e 's|^ROC_CONFIG=.*|ROC_CONFIG=./konta|' -e 's|^ROC_SECRETS=.*|ROC_SECRETS=./secrets|' .env > "$work/.env"
cd "$work"
unset COMPOSE_PROJECT_NAME ROC_LOG_DIR ROC_DATA_DIR ROC_CONFIG ROC_SECRETS ROC_VERSION ROC_UID ROC_GID ROC_BOOT ROC_MOUNT
service=./scripts/roc
rc=0
usage=$("$service" 2>&1) || rc=$?
[[ $rc == 2 && $usage == *"{start|stop|restart|status|logs}"* ]]
expect_stopped() {
    local rc=0
    "$service" status || rc=$?
    [[ $rc == 3 ]]
}
expect_stopped
"$service" start
status=$("$service" status)
[[ $status == *"usługa działa poprawnie"* && $status == *"Brak aktywnych kont"* ]]
cid=$(docker compose ps -q roc)
"$service" start
[[ $(docker compose ps -q roc) == "$cid" ]]
[[ $(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$cid") == unless-stopped ]]
# Nieudane przygotowanie następnej wersji nie może zatrzymać poprzedniej.
printf 'brak-obrazu-%s\n' "$$" > VERSION
printf 'INVALID\n' > Dockerfile
if "$service" restart > restart.log 2>&1; then exit 1; fi
grep -q 'budowa .* nie powiodła się' restart.log
[[ $(docker compose ps -q roc) == "$cid" ]]
printf '%s\n' "${image#*:}" > VERSION
cp konta/demo.ini valid.ini
printf '[konto]\nmoduły = produkcjaa\n' > bad.ini
cat bad.ini > konta/demo.ini
if "$service" restart > restart.log 2>&1; then exit 1; fi
grep -q 'produkcjaa' restart.log
[[ $(docker compose ps -q roc) == "$cid" ]]
cat valid.ini > konta/demo.ini
db=var/data/roc.sqlite3
[[ -s $db ]]
inode=$(stat -c %i "$db")
# Zmień zawartość testowego pliku bez podmiany zamontowanego węzła.
echo 'błędna konfiguracja' > konta/demo.ini
docker restart "$cid" >/dev/null
for ((i=0;i<30;i++)); do
    if grep -q 'konta/demo.ini:1' var/dziennik-Łódź/roc.log; then break; fi
    sleep 1
done
grep -q 'konta/demo.ini:1' var/dziennik-Łódź/roc.log
if "$service" status; then exit 1; fi
cat ../konta/przyklad.example.ini > konta/demo.ini
docker restart "$cid" >/dev/null
for ((i=0;i<40;i++)); do
    if "$service" status >/dev/null; then break; fi
    sleep 1
done
"$service" status
# Nowa wersja bez gotowego obrazu musi zbudować się z lokalnego Dockerfile.
version="smoke-${work##*.}"
if docker image inspect "rocbot:$version" >/dev/null 2>&1; then exit 1; fi
rebuilt="rocbot:$version"
cp ../Dockerfile ../requirements.txt .
cp -R ../src .
printf '%s\n' "$version" > VERSION
sed -i "s/^ROC_VERSION=.*/ROC_VERSION=$version/" .env
"$service" restart
[[ $(docker inspect -f '{{.Config.Image}}' "$(docker compose ps -q roc)") == "$rebuilt" ]]
[[ $inode == "$(stat -c %i "$db")" ]]
[[ $(docker compose ps -q roc) != "$cid" ]]
# Ten sam numer wersji i zmieniony kod też wymagają nowego obrazu, a bez zmian nie.
first=$(docker image inspect -f '{{.Id}}' "$rebuilt")
"$service" restart > restart.log
[[ $(docker image inspect -f '{{.Id}}' "$rebuilt") == "$first" ]]
echo '# zmiana kodu' >> src/rocbot/__init__.py
"$service" restart > restart.log
grep -q 'powstał z innego kodu' restart.log
[[ $(docker image inspect -f '{{.Id}}' "$rebuilt") != "$first" ]]
# Numer, który nie pasuje do kodu, przerywa budowę.
cp .env good.env
sed -i 's/^ROC_VERSION=.*/ROC_VERSION=9.9.9/' .env
if docker compose build roc > build.log 2>&1; then exit 1; fi
grep -q 'a kod ma wersję' build.log
cat good.env > .env
rc=0
timeout 2 "$service" logs > dump || rc=$?
[[ $rc == 124 ]]
grep -q 'operacja=uruchomienie wynik=gotowość' dump
"$service" stop
expect_stopped
ROC_BOOT=1 "$service" start
expect_stopped
"$service" stop
[[ $(grep -c 'operacja=zatrzymanie wynik=zatrzymano' var/dziennik-Łódź/roc.log) -ge 3 ]]
echo "Testy Docker Compose i skryptu init.d zakończyły się pomyślnie."
