#!/usr/bin/env bash
# Only host paths go through cygpath. Python calls adb directly.
set -euo pipefail
umask 077
here="$(cd -- "$(dirname -- "$0")" && pwd)"
out="${1:-deathui-eb-runtime-$(date +%Y%m%d-%H%M%S)}"
if (( $# )); then shift; fi
case "$out" in -h|--help) set -- --help; out=help ;; esac
case "$(uname -s)" in
    MINGW*|MSYS*|CYGWIN*)
        command -v cygpath >/dev/null || { echo "Git Bash cygpath required" >&2; exit 2; }
        here="$(cygpath -am -- "$here")"
        out="$(cygpath -am -- "$out")"
        export MSYS2_ARG_CONV_EXCL='*'
        interpreters=(python python3) ;;
    *) interpreters=(python3 python) ;;
esac
for interpreter in "${interpreters[@]}"; do
    if command -v "$interpreter" >/dev/null && "$interpreter" -c 'import sys; sys.exit(sys.version_info < (3,11))' 2>/dev/null; then
        exec "$interpreter" "$here/eb_runtime.py" "$out" "$@"
    fi
done
echo "Python 3.11 or later required" >&2
exit 2
