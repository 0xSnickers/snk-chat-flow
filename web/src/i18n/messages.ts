import type { AppLocale } from '@/core/i18n/locales';
import { baseMessages, mergeMessages } from '@/core/i18n/messages';

const extra = {
  'zh-CN': {
    common: {
      appName: 'ChatFlow AI',
    },
    nav: {
      diagnostics: 'P0 诊断',
      imports: '接收中心',
      archive: '聊天库',
      analyses: 'AI 报告',
      settings: '设置',
    },
    chatflow: {
      subtitle: '局域网微信聊天记录安全接收、诊断、归档与授权 AI 分析工作台（React + Django）',
      p0BannerTitle: '当前阶段：P0 真机验证门禁（使用合成样本，待补齐双端真实样本）',
      p0BannerDesc:
        '严禁虚构微信导出格式。请先在局域网通过手机 LocalSend 或下方 H5 诊断工具校验真实 ZIP/TXT 结构，再补充正式适配器。',
      receiverCardTitle: 'LocalSend 局域网接收端',
      limitsCardTitle: '安全解包配额（PRD V2.0 §8）',
      quickActionsTitle: '工作流入口',
      diagnosticsTitle: 'P0 上传诊断中心',
      diagnosticsDesc:
        '上传 ZIP 或 TXT 样本，实时执行安全检查、SHA-256 校验、目录树探测与合成解析预览（不会入库）。',
      importsTitle: '接收与导入中心',
      importsDesc: '支持 H5 多文件上传与宿主机 LocalSend inbox 目录只读对账扫描，共用同一解析管线。',
      previewTitle: '解析预览与来源确认',
      archiveTitle: '聊天记录归档库',
      archiveDesc: '按会话与关键字检索已确认归档的消息，并导出为 JSON / Markdown / TXT。',
      analysesTitle: '授权 AI 分析报告',
      analysesDesc:
        '原始聊天默认不发送 AI。先预览脱敏范围并明确授权，再生成带原文证据引用的结构化报告。',
      settingsTitle: '系统与隐私设置',
      settingsDesc: '管理时区、数据保留期限、默认脱敏策略、AI 供应商状态与一键清除个人数据。',
    },
  },
  'en-US': {
    common: {
      appName: 'ChatFlow AI',
    },
    nav: {
      diagnostics: 'P0 Diagnostics',
      imports: 'Import Center',
      archive: 'Chat Archive',
      analyses: 'AI Reports',
      settings: 'Settings',
    },
    chatflow: {
      subtitle:
        'LAN WeChat archive intake, safe ZIP diagnostics, curation, and consent-gated AI analysis (React + Django)',
      p0BannerTitle: 'Current Stage: P0 Real-Device Verification Gate (Synthetic Adapter Active)',
      p0BannerDesc:
        'Real WeChat export schemas are never fabricated. Validate real Android/iOS samples via LocalSend or H5 Diagnostics before adding production adapters.',
      receiverCardTitle: 'LocalSend LAN Receiver',
      limitsCardTitle: 'Safe Unpack Quotas (PRD V2.0 §8)',
      quickActionsTitle: 'Workflow Entrypoints',
      diagnosticsTitle: 'P0 Upload Diagnostics',
      diagnosticsDesc:
        'Inspect ZIP or TXT files for Zip-Slip, symlinks, compression bombs, SHA-256, encoding, and synthetic parse preview without archiving.',
      importsTitle: 'Import & Intake Center',
      importsDesc:
        'Upload batches via H5 or reconcile the read-only LocalSend inbox directory through the same unified pipeline.',
      previewTitle: 'Parse Preview & Source Confirmation',
      archiveTitle: 'Chat Archive',
      archiveDesc:
        'Search confirmed archived messages by conversation or keyword and export to JSON / Markdown / TXT.',
      analysesTitle: 'Consent-Gated AI Reports',
      analysesDesc:
        'Raw chats are never sent to AI by default. Preview redacted scope and grant explicit consent to generate cited reports.',
      settingsTitle: 'System & Privacy Settings',
      settingsDesc:
        'Configure timezone, retention policy, default PII redaction, AI provider status, and personal data purge.',
    },
  },
} satisfies Record<AppLocale, object>;

export const messages = {
  'zh-CN': mergeMessages(baseMessages['zh-CN'], extra['zh-CN']),
  'en-US': mergeMessages(baseMessages['en-US'], extra['en-US']),
};

export type AppMessages = (typeof messages)['zh-CN'];
