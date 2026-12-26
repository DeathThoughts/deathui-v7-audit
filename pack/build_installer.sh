#!/usr/bin/env bash
# Compile the recovery installer for the phone. The same source gives the same bytes on every machine.
#   build_installer.sh /ABSOLUTE/PATH/update-binary
set -euo pipefail
cd "$(dirname "$0")/installer"
GOTOOLCHAIN=go1.24.7 CGO_ENABLED=0 GOOS=linux GOARCH=arm64 \
    go build -trimpath -buildvcs=false -ldflags='-s -w -buildid=' -o "$1" .
