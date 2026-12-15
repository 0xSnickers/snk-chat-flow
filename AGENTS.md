# snk-chat-flow

修改前先读本文件，再读所修改端的 AGENTS.md、README.md 和相关 docs/。

- 前端位于 web/；遵循 features 分层、状态边界、i18n 和主题约定。生成后的 core 归本项目所有。
- 后端位于 server/；遵循 controller/service/repository 分层。接口契约以 server/docs/API_CONTRACT.md 为准。契约变更同步前端和 server/scripts/contract-test.mjs。
- 只修改本项目，不需要修改或同步其他技术栈模板。
- 按对应端说明运行检查；缺少工具链时说明未验证范围。
