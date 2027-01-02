# shellcheck shell=bash
# Starsze instalacje mają kopię skryptu w /etc/init.d. Po git pull używaj
# logiki z tego samego katalogu co compose.yaml, także przez dowiązania rc*.d.
if [[ $(readlink -f "$0") == /etc/init.d/roc && -x $project/scripts/roc && ! $project/scripts/roc -ef /etc/init.d/roc ]]; then
    if [[ ${0##*/} =~ ^[SK][0-9]+roc$ ]]; then export ROC_BOOT=1; fi
    exec "$project/scripts/roc" "$@"
fi
# Odczytaj ustawienia Compose bez wykonywania pliku .env z uprawnieniami administratora.
cd "$project" || { echo "Nie można otworzyć katalogu projektu." >&2; exit 6; }
[[ -f .env ]] || { echo "Brak pliku .env" >&2; exit 6; }
while IFS='=' read -r key value || [[ -n "$key" ]]; do
    case "$key" in
        ''|'#'*) continue ;;
        ROC_*|COMPOSE_PROJECT_NAME)
            [[ $key =~ ^[A-Z_]+$ && $value =~ ^[a-zA-Z0-9_./:+ąćęłńóśźżĄĆĘŁŃÓŚŹŻ-]+$ ]] || { echo "Nieprawidłowy wpis w pliku .env." >&2; exit 6; }
            export "$key=$value" ;;
        *) echo "Niepoprawny klucz .env" >&2; exit 6 ;;
    esac
done < .env
for key in ROC_CONSOLE ROC_MOUNT ROC_DATA_DIR ROC_LOG_DIR ROC_TZ ROC_CONFIG ROC_SECRETS ROC_UID ROC_GID ROC_VERSION ROC_ARCHIVES ROC_RETENTION_DAYS ROC_LOG_BYTES COMPOSE_PROJECT_NAME; do
    [[ -n ${!key-} ]] || { echo "Brak $key" >&2; exit 6; }
done
[[ $ROC_UID =~ ^[0-9]+$ && $ROC_GID =~ ^[0-9]+$ ]] || { echo "Identyfikatory użytkownika i grupy muszą być liczbami." >&2; exit 6; }
compose() {
    docker compose --project-directory "$project" --env-file .env -f compose.yaml "$@"
}

# Kontener czyta katalogi kont i haseł jako ROC_GID. Nowy plik konta nie wymaga ręcznych uprawnień.
private_access() {
    local dir file
    (( EUID == 0 )) || return 0
    for dir in "$ROC_CONFIG" "$ROC_SECRETS"; do
        [[ -d $dir && $(realpath "$dir") != / && $(realpath "$dir") != "$project" ]] || continue
        chgrp -- "$ROC_GID" "$dir" && chmod g+rx -- "$dir"
        for file in "$dir"/*.ini "$dir"/*.json; do
            [[ -f $file && ! -L $file ]] || continue
            chgrp -- "$ROC_GID" "$file" && chmod g+r,o= -- "$file"
        done
    done
}

project_version() {
    local version
    version=$(cat VERSION) || return 6
    [[ $version =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}$ ]] || { echo "Niepoprawny plik VERSION." >&2; return 6; }
    # latest wskazuje zawsze bieżący kod. Stary obraz rozpoznaje odcisk źródeł.
    if [[ $ROC_VERSION != latest && $ROC_VERSION != "$version" ]]; then
        echo "W .env jest ROC_VERSION=$ROC_VERSION. Dla tej usługi używam VERSION=$version. Uzgodnij .env przed ręcznym docker compose up." >&2
        export ROC_VERSION="$version"
    fi
}
