#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ARCHIVE="$SCRIPT_DIR/storage-images.tar"

if [ ! -f "$ARCHIVE" ]; then
  echo "找不到镜像归档：$ARCHIVE" >&2
  exit 1
fi

docker load -i "$ARCHIVE"
echo "已导入 MongoDB 与 MinIO 镜像"
