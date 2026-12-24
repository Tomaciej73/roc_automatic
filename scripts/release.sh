#!/bin/bash
set -eu
exec "$(dirname "$0")/build.sh" release "${1:?Podaj wersję X.Y.Z}"
