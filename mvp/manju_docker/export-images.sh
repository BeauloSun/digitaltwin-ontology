#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ARCHIVE="$SCRIPT_DIR/manju-images.tar"

docker image inspect postgres:18.4 neo4j:2026.06.0 >/dev/null
docker save -o "$ARCHIVE" postgres:18.4 neo4j:2026.06.0
echo "已导出到：$ARCHIVE"

