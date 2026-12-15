# LocalSend 宿主机接收目录配置说明

本文档说明如何在局域网宿主机（Ubuntu / macOS / Windows）上配置官方 LocalSend 桌面客户端与 ChatFlow AI 后端的只读接收目录（PRD V2.0 第 6 节）。

## 1. 架构原则

```mermaid
flowchart TD
  A["Android / iPhone 微信"] --> B["手机 LocalSend"]
  B -->|"同一局域网 TCP/UDP 53317"| C["宿主机桌面 LocalSend"]
  C --> D["宿主机接收目录 /srv/chatflow/inbox"]
  D -->|"只读挂载 /data/inbox:ro"| E["Django 后端对账扫描与监听"]
  F["H5 手动上传 ZIP/TXT"] --> E
  E --> G["独立工作目录 /data/work 与原件库 /data/artifacts"]
```

- 接收目录由 LocalSend 官方客户端独占管理，ChatFlow 后端仅以**只读**方式扫描，默认**不自动删除** LocalSend 原始目录中的文件。
- 禁止将接收目录直接暴露为 Web 静态文件目录。
- 禁止在未通过 P3 安全与跨网测试前开放未鉴权的公网上传端口。

## 2. 宿主机目录准备

### Ubuntu / Linux

```bash
sudo mkdir -p /srv/chatflow/inbox /srv/chatflow/work /srv/chatflow/artifacts
sudo chown -R "$USER:$USER" /srv/chatflow
```

防火墙仅对局域网网段开放 `53317`（示例以 `192.168.1.0/24` 为例，请按实际网段替换）：

```bash
sudo ufw allow from 192.168.1.0/24 to any port 53317 proto tcp
sudo ufw allow from 192.168.1.0/24 to any port 53317 proto udp
```

### macOS / Windows

- macOS：创建 `~/chatflow/inbox`，在系统设置中允许 LocalSend 访问本地网络。
- Windows：创建 `C:\chatflow\inbox`，在 Windows Defender 防火墙中仅允许「专用网络」通过 LocalSend（TCP/UDP 53317）。

## 3. LocalSend 桌面端设置

1. 打开 LocalSend → **设置** → **接收**。
2. 将「保存目录」设为 `/srv/chatflow/inbox`（或对应系统路径）。
3. 将「设备名称（Alias）」设为与后端 `CHATFLOW_RECEIVER_ALIAS` 一致的名称（例如 `ChatFlow-LAN-Receiver`）。
4. 局域网也不默认信任所有人：建议保持「手动确认接收」或仅对已配对设备启用快速保存。

## 4. 连接 ChatFlow AI 后端

### 本地开发模式

在 `server/.env` 中配置：

```dotenv
CHATFLOW_RECEIVER_ALIAS=ChatFlow-LAN-Receiver
CHATFLOW_LOCALSEND_PORT=53317
INBOX_DIR=/srv/chatflow/inbox
WORK_DIR=/srv/chatflow/work
ARTIFACT_DIR=/srv/chatflow/artifacts
```

可通过两种方式消费 `INBOX_DIR` 中的新文件：

1. **H5 手动触发对账扫描**：在「接收中心」点击「扫描宿主机 Inbox 目录」。
2. **后台持续监听进程**：

```bash
cd server
python3 manage.py watch_inbox --owner-email demo@example.com --interval 3
```

### Docker Compose 模式

根目录 `docker-compose.yml` 默认将宿主机 `${CHATFLOW_HOST_INBOX_DIR:-./var/inbox}` 以 `:ro` 只读方式挂载到容器内 `/data/inbox`，并与 `/data/work`、`/data/artifacts` 分离。

## 5. 常见局域网排障清单

| 检查项 | 现象 | 排查方式 |
| --- | --- | --- |
| 同一子网 | 手机搜索不到宿主机 | 确认手机与主机在同一 Wi-Fi / VLAN，未连接访客网络 |
| AP 隔离 | 同 Wi-Fi 但无法互通 | 在路由器管理页关闭「AP 隔离 / 客户端隔离」 |
| iOS 本地网络权限 | iPhone 找不到设备 | 设置 → 隐私与安全性 → 本地网络 → 开启 LocalSend |
| 端口冲突 | 53317 被占用 | 同一主机不要同时运行两个 LocalSend 接收进程 |
