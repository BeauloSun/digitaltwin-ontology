#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ARCHIVE="$SCRIPT_DIR/storage-images.tar"

MONGODB_IMAGE=${MANJU_MONGODB_IMAGE:-mongo:8.0.26-noble}
MINIO_IMAGE=${MANJU_MINIO_IMAGE:-minio/minio:RELEASE.2025-09-07T16-13-09Z-cpuv1}
MINIO_MC_IMAGE=${MANJU_MINIO_MC_IMAGE:-minio/mc:RELEASE.2025-08-13T08-35-41Z-cpuv1}

docker image inspect "$MONGODB_IMAGE" "$MINIO_IMAGE" "$MINIO_MC_IMAGE" >/dev/null
docker save -o "$ARCHIVE" "$MONGODB_IMAGE" "$MINIO_IMAGE" "$MINIO_MC_IMAGE"
echo "已导出 MongoDB/MinIO 镜像到：$ARCHIVE"
