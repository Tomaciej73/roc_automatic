#!/bin/bash
set -euo pipefail
project=$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)
cd "$project"
version=${2-$(cat VERSION)}
number='(0|[1-9][0-9]*)'
pattern="^$number[.]$number[.]$number"
case "${1-}" in
    pre) pattern+="(-pre[.]$number)$" ;;
    release) pattern+='$' ;;
    *) echo "Wybierz wersję wstępną (pre) lub stabilną (release)." >&2; exit 2 ;;
esac
[[ $version =~ $pattern ]] || { echo "Niepoprawna wersja $version" >&2; exit 2; }
export ROC_VERSION="$version"
grep -qx "#ROC_VERSION=$(cat VERSION)" .env.example || { echo "Popraw numer w komentarzu .env.example." >&2; exit 2; }
echo "Sprawdzam konfigurację usługi i składnię skryptów."
docker compose config -q
for script in scripts/*.sh scripts/roc; do bash -n "$script"; done
args=()
if [[ -n ${PIP_CA_FILE-} ]]; then args+=(--secret "id=pip-ca,src=$PIP_CA_FILE"); fi
echo "Sprawdzam kod i uruchamiam testy w obrazie."
docker build --quiet "${args[@]}" --target verify . >/dev/null || { echo "Weryfikacja kodu nie powiodła się." >&2; exit 1; }
candidate="rocbot:candidate-$$"
trap 'docker image rm "$candidate" >/dev/null 2>&1 || :' EXIT
echo "Buduję obraz do testów wersji $version."
docker build --quiet "${args[@]}" --build-arg "VERSION=$version" --build-arg "SOURCE=$(bash scripts/digest.sh)" -t "$candidate" . >/dev/null || { echo "Budowanie obrazu nie powiodło się." >&2; exit 1; }
echo "Sprawdzam obsługę usługi, ponowne uruchamianie i trwałość danych."
scripts/smoke.sh "$candidate"
docker tag "$candidate" "rocbot:$version"
echo "Gotowy obraz lokalny rocbot:$version"
