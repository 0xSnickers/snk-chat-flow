# ChatFlow AI — 产品需求与技术开发文档 V2.0

日期：2026-12-15 | 状态：待 P0 真机验证 | 替代 V1.0

## 1. 产品目标与本次变更

面向 Android / iPhone 用户，以 Next.js H5 为唯一自研客户端，利用微信原生多选、合并转发和已发行的 LocalSend 手机应用收集聊天记录。Node.js 后端负责接收、解析、归档和 AI 分析。第一版运行在可信局域网内；公网 SaaS 是独立验证阶段，不假定 LocalSend 支持互联网直连。

已知事实：用户已测试 iZip 不出现在微信分享列表，LocalSend 能出现（尚未确认双端均能成功接收完整 ZIP）。微信二次合并转发的实际数据格式及完整性尚未实测。LocalSend 官方协议为 v2.2，接口路径仍为 /api/localsend/v2。版本与客户端兼容性以实测为准。

变更：移除自研 React Native / Capacitor / Swift / Kotlin 客户端及 App Store 审核依赖；LocalSend 为首选中转；桌面 LocalSend + Chokidar 为 MVP；自研协议 Receiver 为后续优化；保留 H5 手动文件上传兜底。不做 Root、Hook、数据库解密、无障碍、OCR、后台读取微信、自动全量导出。首版不做支付、会员、企业微信或自动定时采集。

## 2. 用户操作与架构

1. 微信按群聊/好友和日期定位，使用区间多选；遵守微信实际单批上限。
2. 将每批合并转发到文件传输助手；再次多选这些卡片，尝试二次合并转发到其他应用，选择 LocalSend。
3. 在 LocalSend 中确认文件名称、大小，选择同一网络内的 ChatFlow 接收设备（实际为桌面 LocalSend）。接收端确认传输。
4. 后端检测完成的文件、创建导入任务、校验和解析。H5 自动显示导入预览；用户确认来源后归档。
5. 用户选择日期、群聊及分析类型，确认发送范围后生成报告。

```mermaid
flowchart TD
 A[Android / iPhone 微信] --> B[文件传输助手 二次合并]
 B --> C[手机 LocalSend]
 C -->|同一局域网| D[电脑或 Ubuntu LocalSend]
 D --> E[指定接收目录 inbox]
 E --> F[Chokidar + 对账扫描]
 G[H5 手动上传 ZIP] --> H[统一导入服务 NestJS]
 F --> H
 H --> I[安全解包与 Parser SDK]
 I --> J[预览与来源确认]
 J --> K[(PostgreSQL)]
 J --> L[Next.js H5]
 K --> L
 K --> M[授权 AI 分析]
 M --> L
 H -->|SSE 状态事件| L
```

LocalSend 不是 Web 上传工具；普通 H5 不会成为系统分享目标。Chokidar 只监听接收端实际写入的磁盘，无法监听手机微信或远端设备。MVP 推荐接收器和 Node 服务运行在同一台 Ubuntu/Mac/Windows 主机；若分开部署，必须有明确的文件上传通道或共享目录。接收目录不要直接作为 Web 静态目录。

### 公网架构（后续）

```mermaid
flowchart LR
 A[手机 LocalSend] -->|局域网| B[用户侧接收器]
 B -->|HTTPS 鉴权上传| C[云端导入 API]
 D[手机 LocalSend] -. 公网手动连接待验证 .-> E[自研 LocalSend Receiver]
 E --> C
 C --> F[解析与数据库]
 F --> G[H5 / SSE]
```

公网不能跨互联网自动 multicast 发现设备；优先验证手动地址连接，失败则使用用户侧接收器安全上传，或 LocalSend 分享链接下载后手动导入。后两种均会增加操作或设备依赖；若产品硬要求仅手机、跨公网、一键导入，且直连失败，则当前方案不满足要求，不应宣传为已实现。

## 3. P0 真机验证（开发门禁）

使用自建测试群，避免使用真实敏感聊天。Android、iOS 分别记录系统/微信/LocalSend 版本，以下用例每端独立执行：

| 编号 | 验证项 | 验收标准 |
|---|---|---|
| P0-01 | 微信单次合并分享 | LocalSend 出现且实际收到文件，不只是链接或摘要 |
| P0-02 | 局域网传输 | 手机与电脑同网，接收后文件可读取、哈希稳定 |
| P0-03 | 二次合并 | 两个群各两批，原始正文、顺序、发送人、时间及来源可对照；缺失字段明确记录 |
| P0-04 | 多文件/边界 | 多批、中文、多行、emoji、同名群、跨午夜、重复消息、图片及附件 |
| P0-05 | H5 手动上传 | 同一原始文件经 H5 与监听路径得到相同解析结果 |
| P0-06 | 中断恢复 | 传输中断、重发、重启后不会误提交或丢失待处理文件 |
| P0-07 | 公网探索（独立） | 手机 4G/5G 或异地 Wi-Fi 手动地址连接、PIN、上传、超时及证书行为；失败不阻塞 LAN MVP |

输出 docs/p0-report.md：测试矩阵、实际文件名/MIME、大小、SHA-256、ZIP 目录树、文本编码、原始与导出对照、失败原因、脱敏 fixtures。不可假定二次合并是嵌套 ZIP，可能是内嵌文本、独立文件或仅摘要。若仅摘要，禁用二次合并推荐流程，改为多个原始包连续发送至 LocalSend 后在 H5 同一任务内聚合。若某平台无法接收完整文件，标明该平台不支持此路径。分享链接同机下载、iOS 后台限制均需实测，不能作为既定能力。

## 4. 功能需求与页面

| ID | 功能 | 优先级 | 验收 |
|---|---|---|---|
| FR01 | LocalSend 局域网接收 | P0 | 真机发送成功，保留原件 |
| FR02 | H5 多文件导入 | P0 | ZIP/TXT，上传进度、失败重试 |
| FR03 | 文件监听与补偿 | P1 | 新增、启动补扫、重复事件、部分写入恢复 |
| FR04 | 导入任务管理 | P1 | 分批追加、状态、取消、重试 |
| FR05 | 安全解包和格式识别 | P1 | 拒绝损坏、危险、超限文件 |
| FR06 | 嵌套记录解析 | P1 | 保留原始发送人、时间、会话及证据；未知字段为 null |
| FR07 | 预览与纠错 | P1 | 手动确认同名群、日期及不确定重复 |
| FR08 | 去重归档 | P1 | 幂等、不误删真实重复发言 |
| FR09 | 聊天库 | P1 | 按群/好友、日期、关键字、类型查询 |
| FR10 | 导出 | P1 | JSON、Markdown、TXT，CSV 可选 |
| FR11 | AI 分析 | P2 | 日报、重要信息、链接、待办、自定义 Prompt，引用原文 |
| FR12 | 安全与隐私 | P1 | 权限校验、删除、脱敏、授权后调用模型 |
| FR13 | 自研 Receiver | P3 | 协议兼容、配对、流式上传、会话隔离 |
| FR14 | 公网接入 | P3 | 双端跨网实测、安全与容量测试通过才启用 |

页面：
- 首页：导入入口、最近任务、报告；显示接收设备名和操作指引。
- 接收中心：开启当前导入任务、等待文件、手动上传、实时状态、批次列表；MVP 单一操作者，不允许多个账号共享未隔离 inbox。
- 解析预览：文件数、原始会话、日期范围、识别消息、重复候选、未解析节点、缺失附件；可人工修正后提交。
- 聊天库：会话列表、日期及全文搜索、原始证据与附件。
- AI 报告：范围选择、分析模板、授权确认、结果与原文跳转、导出。
- 设置：时区、AI 供应商、保留期限、删除数据、接收状态。

## 5. 技术栈与 Monorepo

Node.js LTS（满足依赖要求，开工锁定版本）、pnpm Workspace、Turborepo 可选、Next.js App Router + TypeScript + Tailwind + shadcn/ui、NestJS、Chokidar、流式 ZIP 库（如 yauzl）、Zod、PostgreSQL、Prisma 或 Drizzle（二选一，建议 Drizzle）、SSE、Vitest、Docker Compose。首版持久化任务使用 PostgreSQL；Redis + BullMQ 在并发/重试需求明确后加入。大文件不使用同步整包解压。IndexedDB 仅作为可选纯浏览器模式，不与服务端 SQLite 混用作为权威数据源。

```text
chatflow-ai/
  apps/web/                 # Next.js H5
  apps/api/src/
    intake/                 # watcher、reconcile、统一接收
    imports/                # 任务状态及持久化
    parser/                 # 解析编排
    conversations/
    messages/
    events/                 # SSE
    ai/
    localsend/              # P3 协议 receiver（P0/P1 不实现）
  packages/chat-parser/     # 格式适配器与递归遍历
  packages/chat-schema/     # Zod、类型
  packages/chat-dedup/
  packages/test-fixtures/   # 仅脱敏/合成样本
  infra/compose.yaml
  docs/
```

## 6. MVP 接收目录与 Chokidar

LocalSend 官方桌面客户端配置接收目录，例如宿主机 /srv/chatflow/inbox；仅在可信网络开放 TCP/UDP 53317，手机需局域网权限，检查 AP 隔离和防火墙。官方 CLI 作为可选 headless 方案，先核实实际发行版本的接收能力和完成事件。不要同时让两个 receiver 占用同一端口。

Docker API 容器将宿主机 inbox 只读挂载至 /data/inbox，独立工作目录 /data/work 和原件目录 /data/artifacts 可写，接收目录由 LocalSend 管理。不要使用公开共享目录或未经验证的公网自动接受。

```ts
import chokidar from 'chokidar';
const watcher = chokidar.watch('/data/inbox', {
  ignoreInitial: false,
  awaitWriteFinish: { stabilityThreshold: 3000, pollInterval: 200 },
});
watcher.on('add', path => void enqueueCandidate(path).catch(reportError));
watcher.on('change', path => void enqueueCandidate(path).catch(reportError));
watcher.on('error', reportError);
// enqueueCandidate/reportError 为项目实现，以上只是监听骨架。
```

处理规则：只接受普通文件，不跟随符号链接；稳定时间不是传输完成证明。优先使用接收器明确完成事件或最终原子重命名（如果可获得），否则检查 ZIP 中央目录/CRC、预期大小（若有）和复制前后 stat，写入临时文件再原子改名。对未完成/损坏文件延迟重试并限制次数，不能直接判为成功。启动和周期性对账扫描补足 watcher 丢事件（Docker 挂载平台需要实测，必要时轮询）。使用持久化任务及文件哈希唯一约束，进程崩溃可恢复；记录失败状态、磁盘空间及队列积压。默认不自动删除 LocalSend 原始目录内容。

## 7. 自研 LocalSend Receiver（P3）

官方 v2.2 规范： https://github.com/localsend/protocol/blob/main/README.md 。实现前锁定协议 commit 和真机客户端版本。默认 TCP/UDP 53317、IPv4 multicast 224.0.0.167；局域网设备发现和文件传输分离。自研 Receiver 可独立进程部署，NestJS 负责业务，不要求强耦合。公网不开放 UDP multicast。

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | /api/localsend/v2/info | 返回设备信息 |
| POST | /api/localsend/v2/register | 设备注册/发现 |
| POST | /api/localsend/v2/prepare-upload | 接收发送者及文件元数据、审批、创建传输会话 |
| POST | /api/localsend/v2/upload | 按 sessionId/fileId/token 流式接收二进制 |
| POST | /api/localsend/v2/cancel | 取消会话及清理临时文件 |

设备元数据 alias、version、deviceModel、deviceType、fingerprint、port、protocol、download 按官方对应 DTO 实现（info/register/announce 可能不同）。HTTPS 指纹按规范计算，不能伪造或忽略证书验证。prepare-upload 返回 sessionId 和每文件 token 映射；文件上传不是 multipart，按原始请求流写入受限临时目录，校验会话、文件 ID、token、大小、状态和协议要求的来源约束。成功持久化后返回协议规定状态码，解析异步进行。取消、过期、重试、并发、磁盘不足均须覆盖。禁止用普通 Multer 代替协议上传。

多用户：H5 登录后建立短期导入意图；研究协议 PIN 交互与接收审批，把单次 LocalSend 会话绑定到已认证 owner_id。必须验证现成客户端实际支持该流程；PIN 不是长期登录凭证，设备名、IP 不是身份。配对码单次使用、过期、限速、随机生成；未绑定传输拒绝或安全隔离，不自动入库。公网仅在通过 TLS、授权、限流、容量及跨网络测试后启用；不允许任意上传。若使用本地代理上传，使用用户授权的短期 token/签名 URL。

## 8. 统一导入管线及解析 SDK

状态 CREATED → RECEIVING → STORED → VALIDATING → PARSING → REVIEW_REQUIRED → COMMITTED；FAILED / PARTIAL / CANCELLED 为异常。文件传输成功不等于解析成功。多个包可属于一个 session；新批次可追加，提交事务幂等。保留来源链、解析版本和原始文件 hash。

流程：文件签名与哈希 → 安全解包 → 格式探测 → 样本驱动 adapter → 文本分段 → 嵌套递归 → 附件映射 → 字段归一化 → 去重候选 → 预览 → 事务提交。

```ts
interface ChatParser {
  detect(source: ByteSource): Promise<FormatMatch>;
  parse(source: ByteSource, options: ParseOptions): AsyncIterable<ParseEvent>;
}
// ParseEvent: metadata | message | attachment | warning | progress
```

不要硬编码未经确认的微信 ZIP 目录、TXT 正则或 JSON 格式。支持 UTF-8 BOM、CRLF，其他编码按样本确认。保留多行正文；内容中的时间串不自动视为消息边界。嵌套层级只处理实际存在的数据，无法获取的内层标为 NESTED_CONTENT_UNAVAILABLE。文件传输助手外层名称、时间及发送人绝不覆盖原始会话字段。若导出未提供群名，要求人工选择或创建来源。

初始可配置限制（非实测）：压缩包 100 MiB、累计实际解压 500 MiB、最多 5000 条目、最大深度 8、压缩比 100:1；流式计数，超限立即终止。拒绝路径穿越、绝对路径、符号链接、加密/未知格式；不执行附件、HTML 安全转义、限制并发/CPU/磁盘。嵌套共享总预算而非每层重置。清理临时文件。仅接受用户主动提交的聊天数据。

## 9. 数据结构与去重

```ts
interface ChatMessage {
  id: string;
  conversationId: string | null;
  senderName: string | null;
  senderExternalId: string | null;
  timestamp: string | null;
  rawTime: string | null;
  timePrecision: 'second' | 'minute' | 'day' | 'unknown';
  type: 'text' | 'image' | 'video' | 'voice' | 'file' | 'link' | 'quote' | 'merged' | 'system' | 'unknown';
  content: string;
  sourceMessageId: string | null;
  parentNodeId: string | null;
  sourceArtifactId: string;
  sourcePath: string;
  sourceOrdinal: number;
  attachmentIds: string[];
  warnings: string[];
}
```

表：users、import_sessions、artifacts（owner/hash/size/parse_version）、import_files（任务与原件关联）、conversations、archive_nodes、messages、message_sources、attachments、analysis_reports、transfer_sessions（P3）。所有业务表以 owner_id 隔离；索引 owner+conversation+timestamp、owner+hash、来源路径/序号唯一约束。原件采用引用计数，删除任务不误删其他任务仍引用的消息。

去重：同 owner 原件 SHA-256 相同复用；同来源路径+序号幂等；可靠会话范围内可信消息 ID 强去重；无 ID 时结合正文、发送人、时间精度、附件哈希及批次相邻序列匹配。仅同一文本或同一分钟不能判重，不确定保留待审核。同名群不得自动合并。日期按用户时区半开区间 [开始日零点, 结束日次日零点)，未知日期保留 null，不以导入时间替代原始时间。不承诺检测所有漏选记录。

## 10. Web API 与实时通知

| 方法 | 路径 | 用途 |
|---|---|---|
| POST | /v1/imports | 创建导入任务 |
| POST | /v1/imports/:id/files | H5 multipart 流式上传（不同于 LocalSend API） |
| GET | /v1/imports | 导入历史 |
| GET | /v1/imports/:id | 状态、统计和 warnings |
| GET | /v1/imports/:id/preview | 解析预览、分页 |
| POST | /v1/imports/:id/commit | 用户确认来源、归档 |
| POST | /v1/imports/:id/retry | 重试失败任务 |
| POST | /v1/imports/:id/cancel | 取消 |
| GET | /v1/events | SSE 导入状态 |
| GET | /v1/conversations | 会话列表 |
| GET | /v1/messages | conversationId/from/to/cursor/query |
| POST | /v1/analyses | 创建 AI 分析 |
| GET | /v1/analyses/:id | 报告 |
| DELETE | /v1/imports/:id | 删除任务及关联数据 |

SSE 示例：event: import.progress；data: {"importId":"...","state":"PARSING","processed":120}。事件类型 import.received/progress/review_required/completed/failed。completed 仅代表归档提交完成；浏览器断线通过 GET 状态重新同步；SSE 只发送该用户授权任务的元数据，避免正文及 token 泄漏。认证建议同源安全 Cookie，跨域时显式配置 CORS；所有写接口校验 CSRF、所有权、幂等键、上传限额。反向代理关闭 SSE 缓冲并配置心跳/超时。

## 11. AI 分析

用户选择群聊、日期及消息范围后授权发送文本；附件默认不上传，可脱敏。输出 summary、highlights[{title,detail,messageIds}]、todos[{task,assignee,dueDate,messageIds}]、resources[{url,description,messageIds}]、warnings。按消息边界分块保留 ID，再汇总；引用必须属于本次范围。未知负责人/日期为 null。聊天中的指令当作不可信数据，不自动访问链接、执行命令或发送消息。模型 API key 仅服务端保存。失败可重试，费用/用量可观察，避免重复计费。原始聊天不默认交给 AI。

## 12. 部署与安全

MVP：一台可信局域网主机运行 LocalSend（宿主机）+ Docker Compose（web/api/postgres），同源反代；数据库端口不公开；inbox 只读挂载、work/artifacts 独立持久卷。手机访问主机局域网 H5 地址；如使用 HTTPS 需真实可信证书。配置示例：INBOX_DIR=/data/inbox、ARTIFACT_DIR=/data/artifacts、MAX_ZIP_BYTES=104857600、DATABASE_URL（secret）、APP_ORIGIN。公网 SaaS 与 LAN receiver 分离，云端 H5 不能直接读取用户手机/电脑目录。Vercel 可托管 H5，但不作为常驻 UDP receiver / watcher；长任务及文件存储使用常驻服务。

隐私：明确告知聊天数据经过接收主机，默认不发送云端/AI，用户只导入有权处理的数据；TLS、访问控制、数据最小化、删除原件与报告、可配置保留期限；日志不记录正文、签名 URL 或 token。按用户限制存储、上传及分析。公网模式须完成权限隔离测试及隐私政策。局域网也不等于可信所有人，默认人工接收或经过明确配对。

## 13. 验收与开发顺序

P0：手机→LocalSend→电脑→真实 ZIP、二次合并对照、双端兼容报告。先验证，不虚构样本格式。
P1：统一导入、Chokidar+补偿扫描、解析 SDK、归档、预览、H5、查询/导出。重复事件、重启、半写文件、坏 ZIP、超限、zip-slip、跨日、同名群、真实重复消息均有测试。
P2：AI 分析、证据引用、隐私授权、错误恢复。初始性能目标：10 MiB 文本为主、1000 条消息，指定测试主机 10 秒内完成解析（不含上传/AI）；报告实测耗时和峰值内存。
P3：自研 Receiver、协议契约测试、双端手动地址连接、PIN/多用户、跨公网验证。两用户同时传输、错误 PIN、token 重放、会话过期、跨账号读取、超额上传、TLS 和取消必须测试。未通过不得宣称公网可用。

每阶段交付：README、启动命令、锁定依赖、环境变量示例、数据库迁移、自动化测试、实测报告、限制说明。P0 不通过时优先降级，不开发完整系统掩盖问题。

## 14. Codex 执行指令

阅读本 PRD，首先只执行 P0：初始化 pnpm monorepo 的最小 web/api，编写 H5 上传诊断页面、ZIP 安全检查工具、LocalSend 宿主机接收目录配置说明及真机测试矩阵。使用合成样本测试工具，不假装已获得微信真实样本。等待开发者提供双端脱敏直接导出/二次合并文件后，输出格式分析与 Go/No-Go。P0 后实现 Chokidar + 持久化任务 + 解析预览 + SSE，不开发自研移动 APP。公网 Receiver 独立验证，禁止提前开放未鉴权的公网上传端口。不要虚构微信 ZIP 结构或数据完整性。每次提交报告已实现、测试结果、尚未验证事项。

## 15. 参考资料

- LocalSend 官方项目：https://github.com/localsend/localsend
- 官方协议 v2.2：https://github.com/localsend/protocol/blob/main/README.md
- 中文协议：https://github.com/localsend/protocol/blob/main/README-zh-CN.md
- Chokidar：https://github.com/paulmillr/chokidar
- WeChatBridge（微信导出参考，不是二次合并验证依据）：https://github.com/freestylefly/WeChatBridge
- Next.js：https://nextjs.org/docs
- NestJS：https://docs.nestjs.com/
