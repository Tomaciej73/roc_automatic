#!/bin/bash
# Odcisk plików, z których powstaje obraz. Bez argumentów i bez zapisu na dysku.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
find Dockerfile VERSION requirements.txt src -type f ! -path '*/__pycache__/*' -print0 |
    LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1
