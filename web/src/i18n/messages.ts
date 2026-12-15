import type { AppLocale } from '@/core/i18n/locales';
import { baseMessages, mergeMessages } from '@/core/i18n/messages';

const extra = {
  'zh-CN': {
    common: {
      appName: 'ChatFlow AI',
    },
    nav: {
      diagnostics: '诊断',
      imports: '接收中心',
      archive: '聊天库',
      analyses: 'AI 报告',
      settings: '设置',
    },
    chatflow: {
      subtitle: '局域网聊天记录接收、归档与 AI 分析',
      receiverCardTitle: 'LocalSend 接收端',
      quickActionsTitle: '快捷入口',
      diagnosticsTitle: '文件诊断',
      diagnosticsDesc: '安全校验 ZIP / TXT 结构与编码',
      importsTitle: '接收中心',
      importsDesc: '扫描 LocalSend 目录或手动上传',
      previewTitle: '导入预览',
      archiveTitle: '聊天库',
      archiveDesc: '检索与导出已归档消息',
      analysesTitle: 'AI 报告',
      analysesDesc: '脱敏预览并生成结构化分析',
      settingsTitle: '设置',
      settingsDesc: '偏好、隐私与运行状态',
    },
  },
  'en-US': {
    common: {
      appName: 'ChatFlow AI',
    },
    nav: {
      diagnostics: 'Diagnostics',
      imports: 'Imports',
      archive: 'Archive',
      analyses: 'AI Reports',
      settings: 'Settings',
    },
    chatflow: {
      subtitle: 'LAN chat intake, archive, and AI analysis',
      receiverCardTitle: 'LocalSend Receiver',
      quickActionsTitle: 'Quick Access',
      diagnosticsTitle: 'File Diagnostics',
      diagnosticsDesc: 'Inspect ZIP / TXT structure and encoding',
      importsTitle: 'Imports',
      importsDesc: 'Scan LocalSend inbox or upload files',
      previewTitle: 'Import Preview',
      archiveTitle: 'Archive',
      archiveDesc: 'Search and export archived messages',
      analysesTitle: 'AI Reports',
      analysesDesc: 'Preview redaction and generate reports',
      settingsTitle: 'Settings',
      settingsDesc: 'Preferences, privacy, and runtime status',
    },
  },
} satisfies Record<AppLocale, object>;

export const messages = {
  'zh-CN': mergeMessages(baseMessages['zh-CN'], extra['zh-CN']),
  'en-US': mergeMessages(baseMessages['en-US'], extra['en-US']),
};

export type AppMessages = (typeof messages)['zh-CN'];
