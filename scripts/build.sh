#!/bin/bash
set -euo pipefail
project=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
cd "$project"
version=${2:-$(cat VERSION)}
number='(0|[1-9][0-9]*)'
pattern="^$number[.]$number[.]$number"
case "$1" in
    pre) pattern+="(-pre[.]$number)$" ;;
    release) pattern+='$' ;;
    *) exit 2 ;;
esac
[[ $version =~ $pattern ]] || { echo "Niepoprawna wersja $version" >&2; exit 2; }
export ROC_VERSION="$version"
docker compose config -q
for script in scripts/*.sh scripts/roc; do bash -n "$script"; done
args=()
if [[ -n ${PIP_CA_FILE:-} ]]; then args+=(--secret "id=pip-ca,src=$PIP_CA_FILE"); fi
docker build "${args[@]}" --target verify .
candidate="rocbot:candidate-$$"
trap 'docker image rm "$candidate" >/dev/null 2>&1 || :' EXIT
docker build "${args[@]}" --build-arg "VERSION=$version" -t "$candidate" .
scripts/smoke.sh "$candidate"
docker tag "$candidate" "rocbot:$version"
echo "rocbot:$version"
