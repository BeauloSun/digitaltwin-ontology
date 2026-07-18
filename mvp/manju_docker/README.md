# Manju Docker 镜像归档

`manju-images.tar` 是 Docker 标准镜像归档，同时包含当前两个运行容器使用的镜像：

- `postgres:18.4`
- `neo4j:2026.06.0`

## 一键导入

确保 Docker 已启动，然后运行：

```sh
./import-images.sh
```

等价的 Docker 原生命令：

```sh
docker load -i manju-images.tar
```

可在导入前校验文件完整性：

```sh
shasum -a 256 -c SHA256SUMS
```

## 重新导出

```sh
./export-images.sh
```

## 重要说明

镜像归档只包含镜像，不包含 PostgreSQL 和 Neo4j 的数据库数据。当前数据分别位于 Docker volumes：

- `manju-mvp_postgresql_data`
- `manju-mvp_neo4j_data`
- `manju-mvp_neo4j_logs`

如果目标是把数据库内容也迁移到另一台机器，需要另外备份并恢复这些 volumes。该归档来自 Linux ARM64 镜像；在 Apple Silicon 或其他 ARM64 Docker 主机上可原生运行。
