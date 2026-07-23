# Manju Docker 镜像归档

两个 Docker 标准镜像归档都通过 Git LFS 管理：

- `manju-images.tar` 是保持不变的核心归档，包含 `postgres:18.4` 和
  `neo4j:2026.06.0`。
- `storage-images.tar` 是 MongoDB/MinIO 存储归档，包含：

  - `mongo:8.0.26-noble`
  - `minio/minio:RELEASE.2025-09-07T16-13-09Z-cpuv1`
  - `minio/mc:RELEASE.2025-08-13T08-35-41Z-cpuv1`

Embedding API 使用 `ollama/ollama:0.32.1`，模型权重位于独立的
`manju-mvp_ollama_data` volume。为避免让数据库离线包额外增加数 GB，当前
归档不包含 Ollama 镜像或 `qwen3-embedding:0.6b` 权重；首次启动 Embedding
服务时需要联网下载。

## 一键导入

确保 Docker 已启动，然后运行：

```sh
cd manju_docker
./import-images.sh
./import-storage-images.sh
```

等价的 Docker 原生命令：

```sh
cd manju_docker
docker load -i manju-images.tar
docker load -i storage-images.tar
```

可在导入前校验文件完整性：

```sh
cd manju_docker
shasum -a 256 -c SHA256SUMS
```

## 重新导出

```sh
cd manju_docker
# 只重建 MongoDB/MinIO 归档，不改动 PostgreSQL/Neo4j 核心归档。
./export-storage-images.sh
```

仅在确实需要更新 PostgreSQL 或 Neo4j 固定镜像时，才运行
`./export-images.sh` 重建核心归档。

## 重要说明

镜像归档只包含镜像，不包含数据库或对象数据。当前数据分别位于 Docker volumes：

- `manju-mvp_postgresql_data`
- `manju-mvp_mongodb_data`
- `manju-mvp_minio_data`
- `manju-mvp_neo4j_data`
- `manju-mvp_neo4j_logs`
- `manju-mvp_ollama_data`

如果目标是把数据库内容也迁移到另一台机器，需要另外备份并恢复这些 volumes。
归档来自 Linux ARM64 镜像；在 Apple Silicon 或其他 ARM64 Docker 主机上可原生运行。
