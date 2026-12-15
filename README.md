# ChatFlow AI (`snk-chat-flow`)

基于 [`0xSnickers/snk-fullstack-template`](https://github.com/0xSnickers/snk-fullstack-template) 架构构建的 **React.js + Python (Django 5 + DRF)** 全栈项目，落实《ChatFlow AI 产品需求与技术开发文档 V2.0》的 P0 门禁诊断工具与局域网 P1 统一导入骨架。

## 当前阶段与诚实声明

- **当前状态**：P0 真机验证工具与 P1 核心导入管线骨架已就绪，**尚未接入真实微信 Android/iOS 样本**。
- **解析适配器**：当前内置 `synthetic-generic-v1` 合成/通用诊断适配器，严禁虚构微信 ZIP 目录或字段格式。待真机样本按 `docs/p0-test-matrix.md` 验证完毕后，再扩展正式微信格式适配器。
- **安全边界**：仅面向可信局域网 MVP，**未开放**未鉴权的公网上传端口；LocalSend 接收目录仅只读扫描，默认不删除原件。

## 架构概览

```mermaid
flowchart TD
  A["React 19 + Vite + TypeScript (web/)"] -->|"/api/v1/*"| B["Django 5 + DRF (server/)"]
  C["LocalSend 宿主机接收目录 (只读)"] -->|"watch_inbox / 对账扫描"| B
  B --> D["安全 ZIP 检测器 (Zip-Slip/炸弹/深度限制)"]
  D --> E["Pluggable ChatParser SDK"]
  E --> F["预览确认与幂等归档 (PostgreSQL / SQLite)"]
  B -->|"SSE /api/v1/chatflow/events"| A
```

```text
snk-chat-flow/
├── web/                              # React 19 + Vite + TypeScript + Tailwind + shadcn/ui
│   └── src/
│       ├── features/chatflow/        # API 封装、类型、诊断展示组件与单测
│       └── pages/                    # Home / Diagnostics / Imports / ImportPreview / Archive
├── server/                           # Django 5 + DRF + PyJWT + Pytest + Ruff
│   ├── apps/
│   │   ├── core/                     # 统一响应契约、健康检查、异常处理
│   │   ├── auth/                     # JWT Access Token + HttpOnly Refresh Cookie
│   │   ├── users/                    # 用户模型与演示账号种子
│   │   └── intake/                   # ChatFlow 核心：ZIP 安全检测、Parser SDK、统一管线、Inbox 对账、SSE
│   └── tests/test_intake.py          # 安全解包、P0-05 一致性、幂等归档、多租户隔离测试
├── docs/
│   ├── localsend-host-setup.md       # LocalSend 宿主机接收目录与防火墙配置
│   └── p0-test-matrix.md             # P0-01 ~ P0-07 双端真机验证矩阵与 Go/No-Go 模板
└── docker-compose.yml                # 局域网 PostgreSQL + Django API（只读挂载 /data/inbox）
```

## 已实现功能

| 模块 | 说明 | 接口 / 页面 |
| --- | --- | --- |
| P0 上传诊断中心 | 安全检测 ZIP/TXT（Zip-Slip、绝对路径、符号链接、加密包、压缩比/累计解压/条目/深度共享预算）、SHA-256、编码探测、目录树、合成解析预览、导出诊断 JSON | `/diagnostics` · `POST /api/v1/chatflow/diagnostics/inspect` |
| 统一导入管线 | 状态机 `CREATED -> RECEIVING -> STORED -> VALIDATING -> PARSING -> REVIEW_REQUIRED -> COMMITTED`；原件按 `owner + sha256` 去重与引用计数 | `/imports` · `/api/v1/chatflow/imports` |
| LocalSend Inbox 对账 | 只读扫描宿主机 `INBOX_DIR`，跳过符号链接与未稳定文件，复用与 H5 上传完全一致的解析管线 | `POST /api/v1/chatflow/inbox/reconcile` · `manage.py watch_inbox` |
| 解析预览与幂等归档 | 展示识别会话、时间范围、告警与重复候选；同名群不自动合并，需人工确认名称后幂等入库 | `/imports/:id/preview` · `POST /api/v1/chatflow/imports/:id/commit` |
| 聊天库与多格式导出 | 按会话与关键字查询已归档消息，支持导出 JSON / Markdown / TXT | `/archive` · `GET /api/v1/chatflow/messages/export` |
| 实时事件流（SSE） | 仅推送当前登录用户授权任务的元数据事件，不泄漏正文与凭证 | `GET /api/v1/chatflow/events` |

## 快速启动

### 1. 启动后端（Django）

```bash
cd server
cp .env.example .env
# 零依赖本地开发可注释 .env 中的 DATABASE_URL 以自动使用 SQLite
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]" 2>/dev/null || uv sync
python3 manage.py migrate
python3 manage.py runserver 0.0.0.0:9000
```

默认开发演示账号（`SEED_DEMO_USER=true` 时自动初始化）：`demo@example.com` / `password123`。

可选启动宿主机 LocalSend 接收目录后台监听：

```bash
cd server
python3 manage.py watch_inbox --owner-email demo@example.com --interval 3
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

### 3. 自动化检查

```bash
# 后端测试与代码规范
cd server && pytest -v && ruff check .

# 前端 Lint、类型检查、单元测试与生产构建
cd web && npm run check
```

## 尚未验证事项（待真机执行）

- `P0-01 ~ P0-04`：Android 与 iOS 真机微信单次合并 / 二次合并转发至 LocalSend 的真实文件结构与完整性。
- `P0-06`：真机大文件传输中断与宿主机重启恢复。
- `P0-07`：跨公网手动地址连接与证书行为（不阻塞 LAN MVP）。
- `P2 / P3`：AI 分析报告与自研 LocalSend v2.2 协议 Receiver（待 P0 门禁通过后按阶段排期）。
