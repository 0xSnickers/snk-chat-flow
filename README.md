# ChatFlow AI (`snk-chat-flow`)

基于 [`0xSnickers/snk-fullstack-template`](https://github.com/0xSnickers/snk-fullstack-template) 架构构建的 **React.js + Python (Django 5 + DRF)** 全栈项目，落实《ChatFlow AI 产品需求与技术开发文档 V2.0》的 P0 门禁诊断工具、局域网 P1 统一导入与归档管线，以及 P2 AI 分析与运行配置模块。

## 当前阶段与诚实声明

- **当前状态**：P0 真机验证诊断工具、P1 核心导入与归档管线、P2 AI 分析工作台（`/analyses`）与运行设置（`/settings`）已实现并完成自动化测试，但**尚未接入真实微信 Android/iOS 样本**（P0 真机门禁待执行）。
- **解析适配器**：当前内置 `synthetic-generic-v1` 合成/通用诊断适配器，严禁虚构微信 ZIP 目录或字段格式。待真机样本按 `docs/p0-test-matrix.md` 验证完毕后，再扩展正式微信格式适配器。
- **安全边界**：仅面向可信局域网 MVP，**未开放**未鉴权的公网上传端口；LocalSend 接收目录仅只读扫描，默认不删除原件。

## 架构概览

```mermaid
flowchart TD
  LAN["局域网设备浏览器 (http://宿主机IP:8080)"] --> N["Nginx 同源反向代理 (web/)"]
  N -->|"静态资源 / SPA"| A["React 19 + Vite + TypeScript (web/)"]
  N -->|"/api/* & SSE /api/v1/chatflow/events"| B["Django 5 + DRF (server/)"]
  C["LocalSend 宿主机接收目录 (只读)"] -->|"watch_inbox / 对账扫描"| B
  B --> D["安全 ZIP 检测器 (Zip-Slip/炸弹/深度限制)"]
  D --> E["Pluggable ChatParser SDK"]
  E --> F["预览确认与幂等归档 (PostgreSQL / SQLite)"]
  F --> G["P2 AI 分析工作台 (local-extractive / OpenAI-compatible)"]
```

```text
snk-chat-flow/
├── web/                              # React 19 + Vite + TypeScript + Tailwind + shadcn/ui
│   ├── Dockerfile                    # 多阶段构建（node:26-alpine + nginx:1.27-alpine）
│   ├── nginx.conf                    # 同源反向代理（SPA 回退、/api/ 与 SSE 长连接透传）
│   ├── .dockerignore                 # 容器构建忽略规则
│   └── src/
│       ├── features/chatflow/        # API 封装、类型、诊断与分析组件与单测
│       └── pages/                    # Home / Diagnostics / Imports / ImportPreview / Archive / Analyses / Settings
├── server/                           # Django 5 + DRF + PyJWT + Pytest + Ruff
│   ├── apps/
│   │   ├── core/                     # 统一响应契约、健康检查、异常处理
│   │   ├── auth/                     # JWT Access Token + HttpOnly Refresh Cookie
│   │   ├── users/                    # 用户模型与演示账号种子
│   │   └── intake/                   # ChatFlow 核心：ZIP 安全检测、Parser SDK、统一管线、Inbox 对账、SSE、AI 分析
│   └── tests/test_intake.py          # 安全解包、P0-05 一致性、幂等归档、多租户隔离与 AI 分析测试
├── docs/
│   ├── localsend-host-setup.md       # LocalSend 宿主机接收目录与防火墙配置
│   └── p0-test-matrix.md             # P0-01 ~ P0-07 双端真机验证矩阵与 Go/No-Go 模板
├── docker-compose.yml                # 生产安全基线（强制密钥、Nginx 同源反代、内部 API、共享数据卷、可选 watcher）
└── docker-compose.dev.yml            # 本地开发覆盖配置（开箱即用开发密钥、演示账号与 127.0.0.1:9000 API 调试端口）
```

## 已实现功能

| 模块 | 说明 | 接口 / 页面 |
| --- | --- | --- |
| P0 上传诊断中心 | 安全检测 ZIP/TXT（Zip-Slip、绝对路径、符号链接、加密包、压缩比/累计解压/条目/深度共享预算）、SHA-256、编码探测、目录树、合成解析预览、导出诊断 JSON | `/diagnostics` · `POST /api/v1/chatflow/diagnostics/inspect` |
| 统一导入管线 | 状态机 `CREATED -> RECEIVING -> STORED -> VALIDATING -> PARSING -> REVIEW_REQUIRED -> COMMITTED`；原件按 `owner + sha256` 去重与引用计数 | `/imports` · `/api/v1/chatflow/imports` |
| LocalSend Inbox 对账 | 只读扫描宿主机 `INBOX_DIR`，跳过符号链接与未稳定文件，复用与 H5 上传完全一致的解析管线 | `POST /api/v1/chatflow/inbox/reconcile` · `manage.py watch_inbox` |
| 解析预览与幂等归档 | 展示识别会话、时间范围、告警与重复候选；同名群不自动合并，需人工确认名称后幂等入库 | `/imports/:id/preview` · `POST /api/v1/chatflow/imports/:id/commit` |
| 聊天库与多格式导出 | 按会话与关键字查询已归档消息，支持导出 JSON / Markdown / TXT | `/archive` · `GET /api/v1/chatflow/messages/export` |
| P2 AI 分析工作台 | 基于已归档会话生成摘要、待办与关键主题（默认 `local-extractive` 离线抽取，支持服务端配置 OpenAI-compatible 提供方，API Key 仅服务端保存） | `/analyses` · `/api/v1/chatflow/analyses` |
| 运行设置与诊断配置 | 查看局域网 Receiver 信息、安全配额、AI 提供方状态与基础运行参数 | `/settings` · `/api/v1/chatflow/settings` |
| 实时事件流（SSE） | 仅推送当前登录用户授权任务的元数据事件，不泄漏正文与凭证 | `GET /api/v1/chatflow/events` |

## 快速启动

### 1. 启动后端（Django）

```bash
cd server
cp .env.example .env
# 默认使用 SQLite；需要 PostgreSQL 时取消 .env 中 DATABASE_URL 的注释
uv sync
uv run python manage.py migrate
uv run python manage.py runserver 0.0.0.0:9000
```

默认开发演示账号（`SEED_DEMO_USER=true` 时自动初始化）：`demo@example.com` / `password123`。

可选启动宿主机 LocalSend 接收目录后台监听：

```bash
cd server
uv run python manage.py watch_inbox --owner-email demo@example.com --interval 3
```

### 2. 启动前端（React + Vite）

需要 Node.js 26（与 `snk-fullstack-template` 一致）：

```bash
cd web
cp .env.example .env.local
npm install
npm run dev
```

访问 `http://localhost:5173`，前端默认请求 `http://localhost:9000/api/v1`。

### 3. Docker Compose 启动与局域网访问（本地开发 vs 生产）

Compose 内置 `web` 容器（基于 `nginx:1.27-alpine`），提供**同源反向代理**：前端静态页面与 `/api/*`（含 `/api/v1/chatflow/events` SSE 长连接）统一通过 `${CHATFLOW_WEB_PORT:-8080}` 对外暴露，生产模式下 `api` 仅在 Docker 内部网络可达。

启动后，同一局域网内的手机或电脑可直接访问：

```text
http://<宿主机局域网IP>:8080
```

如需自定义对外端口，可通过 `CHATFLOW_WEB_PORT` 覆盖（默认 `8080`）。

#### 本地开发（使用 `docker-compose.dev.yml` 覆盖配置）

`docker-compose.dev.yml` 提供开箱即用的开发密钥与演示账号配置（`DJANGO_DEBUG=true`、`SEED_DEMO_USER=true`、`ALLOW_PUBLIC_REGISTRATION=true`），并额外将 `api` 映射至 `127.0.0.1:9000` 以便本地直接调试接口：

```bash
# 启动 PostgreSQL + Django API + Nginx 前端反代（局域网访问 :8080，本地 API 调试 :9000）
docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build

# 同时启用 LocalSend 接收目录自动监听（watcher profile）
LOCALSEND_INBOX_HOST_DIR=./.local-inbox \
  docker compose -f docker-compose.yml -f docker-compose.dev.yml --profile watcher up --build
```

#### 生产部署（直接使用 `docker-compose.yml`）

`docker-compose.yml` 默认关闭 `DJANGO_DEBUG`、`SEED_DEMO_USER` 与 `ALLOW_PUBLIC_REGISTRATION`，隐藏 `api` 宿主机端口（全部经 `web` 同源反代），并强制要求注入 `POSTGRES_PASSWORD`、`DJANGO_SECRET_KEY`、`JWT_SECRET`（至少 32 字符）：

```bash
export POSTGRES_PASSWORD="replace-with-strong-db-password"
export DJANGO_SECRET_KEY="replace-with-strong-django-secret"
export JWT_SECRET="replace-with-at-least-32-char-random-secret"
# 将 <宿主机局域网IP> 替换为实际局域网地址或内网域名，以便局域网通过 http://<宿主机局域网IP>:8080 访问
export DJANGO_ALLOWED_HOSTS="127.0.0.1,localhost,<宿主机局域网IP>,chatflow.lan"
export LOCALSEND_INBOX_HOST_DIR="/path/to/localsend/inbox"
# 可选：自定义前端反代端口（默认 8080）
# export CHATFLOW_WEB_PORT=8080

# 启动 PostgreSQL + Django API + Nginx 前端反代
docker compose up -d --build

# 如需自动监听 LocalSend 接收目录，额外启用 --profile watcher 并指定归属账号邮箱
export CHATFLOW_WATCHER_OWNER_EMAIL="owner@example.com"
docker compose --profile watcher up -d --build
```

### 4. 运维与过期数据清理

支持通过管理命令清理过期的临时工作区与历史数据，建议先执行 `--dry-run` 预检再正式清理：

```bash
cd server

# 仅预演并输出待清理统计，不执行删除
uv run python manage.py purge_expired_data --dry-run

# 确认无误后执行清理
uv run python manage.py purge_expired_data
```

### 5. 自动化检查

```bash
# 后端测试与代码规范
cd server && uv run pytest -v && uv run ruff check .

# 前端 Lint、类型检查、单元测试与生产构建
cd web && npm run check
```

## 尚未验证事项（待真机执行）

- `P0-01 ~ P0-04`：Android 与 iOS 真机微信单次合并 / 二次合并转发至 LocalSend 的真实文件结构与完整性（P0 真机门禁）。
- `P0-06`：真机大文件传输中断与宿主机重启恢复。
- `P0-07`：跨公网手动地址连接与证书行为（不阻塞 LAN MVP）。
- `P3`：自研 LocalSend v2.2 协议 Receiver 与正式微信格式适配器（待 P0 真机样本验证通过后排期）。
