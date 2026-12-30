# shellcheck shell=bash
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
