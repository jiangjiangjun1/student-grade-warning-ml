# 部署与运行

## 容器启动

```bash
export DJANGO_SECRET_KEY="replace-with-a-random-secret"
export DJANGO_ALLOWED_HOSTS="localhost,127.0.0.1"
docker compose up --build -d
```

服务启动时自动执行数据库迁移、静态资源收集，并由 Gunicorn 提供服务。健康检查端点：

```text
GET /health/
```

容器使用非 root 用户运行。

首次启动后按需生成演示数据：

```bash
docker compose exec web python manage.py seed_demo_data
```

## 持久化

- SQLite：`/app/data/db.sqlite3`
- 上传文件与模型产物：`/app/data/media`
- Compose 命名卷：`app_data`

备份示例：

```bash
docker run --rm \
  -v student-grade-warning-ml_app_data:/data \
  -v "$PWD/artifacts/backup:/backup" \
  alpine tar czf /backup/app-data.tar.gz -C /data .
```

请根据实际 Compose 项目名调整卷名。

## 环境变量

| 变量 | 默认值 | 用途 |
|---|---|---|
| `DJANGO_SECRET_KEY` | 开发默认值 | 生产环境必须替换 |
| `DJANGO_DEBUG` | `1` | Compose 中设为 `0` |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver` | 逗号分隔主机名 |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | 空 | HTTPS 域名来源 |
| `DJANGO_DB_PATH` | `db.sqlite3` | SQLite 路径 |
| `DJANGO_MEDIA_ROOT` | `media` | 上传文件与模型目录 |
| `DJANGO_STATIC_ROOT` | `staticfiles` | 收集后的静态资源 |
| `GUNICORN_WORKERS` | `2` | Gunicorn worker 数 |
| `GUNICORN_TIMEOUT` | `120` | 单请求超时秒数 |

HTTPS 部署时还需设置：

```bash
export DJANGO_SECURE_SSL_REDIRECT=1
export DJANGO_SESSION_COOKIE_SECURE=1
export DJANGO_CSRF_COOKIE_SECURE=1
export DJANGO_SECURE_HSTS_SECONDS=31536000
export DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=1
export DJANGO_SECURE_HSTS_PRELOAD=1
export DJANGO_CSRF_TRUSTED_ORIGINS="https://your-domain.example"
```

## 审计

关键操作写入只追加的 `AuditEvent`：

- 数据导入成功、失败和幂等复用
- 模型启用
- 批量预测成功、失败和幂等复用
- 干预创建、状态更新和重分派
- 期末回验成功和幂等复用
- 报表导出范围与行数

每条记录包含操作者、动作、结果、对象、对象 ID、详情和服务器时间。
