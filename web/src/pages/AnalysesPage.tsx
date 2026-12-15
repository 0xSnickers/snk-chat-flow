import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Download, Eye, ShieldAlert, Sparkles, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  createAnalysis,
  deleteAnalysis,
  getAnalysis,
  listAnalyses,
  listConversations,
  previewAnalysisScope,
} from '@/features/chatflow/api/chatflowApi';
import type {
  AnalysisReport,
  AnalysisScopePreview,
  AnalysisTemplateType,
  ParsedMessage,
} from '@/features/chatflow/types';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';

const TEMPLATE_OPTIONS: Array<{ value: AnalysisTemplateType; label: string }> = [
  { value: 'daily_brief', label: '群聊日报（综合摘要 + 要点 + 待办 + 链接）' },
  { value: 'highlights', label: '重要信息与决策提取' },
  { value: 'todos', label: '待办与行动项跟踪' },
  { value: 'resources', label: '链接与参考资料整理' },
  { value: 'custom', label: '自定义分析 Prompt' },
];

export function AnalysesPage() {
  const { t } = useTranslation();
  useDocumentTitle(t('nav.analyses'));
  const queryClient = useQueryClient();

  const [conversationId, setConversationId] = useState('');
  const [templateType, setTemplateType] = useState<AnalysisTemplateType>('daily_brief');
  const [customPrompt, setCustomPrompt] = useState('');
  const [maskPii, setMaskPii] = useState(true);
  const [consentConfirmed, setConsentConfirmed] = useState(false);
  const [scopePreview, setScopePreview] = useState<AnalysisScopePreview | null>(null);
  const [activeReport, setActiveReport] = useState<AnalysisReport | null>(null);
  const [highlightedMessage, setHighlightedMessage] = useState<ParsedMessage | null>(null);

  const conversationsQuery = useQuery({
    queryKey: ['chatflow', 'conversations'],
    queryFn: listConversations,
  });

  const reportsQuery = useQuery({
    queryKey: ['chatflow', 'analyses'],
    queryFn: listAnalyses,
  });

  const previewMutation = useMutation({
    mutationFn: () =>
      previewAnalysisScope({
        conversationId: conversationId || undefined,
        maskPii,
      }),
    onSuccess: (data) => {
      setScopePreview(data);
      setConsentConfirmed(false);
    },
  });

  const createMutation = useMutation({
    mutationFn: () =>
      createAnalysis({
        conversationId: conversationId || undefined,
        templateType,
        customPrompt: customPrompt.trim() || undefined,
        maskPii,
        consentConfirmed,
      }),
    onSuccess: (report) => {
      setActiveReport(report);
      setHighlightedMessage(null);
      setConsentConfirmed(false);
      queryClient.invalidateQueries({ queryKey: ['chatflow', 'analyses'] });
    },
  });

  const detailMutation = useMutation({
    mutationFn: (id: string) => getAnalysis(id),
    onSuccess: (report) => {
      setActiveReport(report);
      setHighlightedMessage(null);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteAnalysis,
    onSuccess: (_res, deletedId) => {
      if (activeReport?.id === deletedId) {
        setActiveReport(null);
      }
      queryClient.invalidateQueries({ queryKey: ['chatflow', 'analyses'] });
    },
  });

  const handleExportMarkdown = (report: AnalysisReport) => {
    const lines = [
      `# ${report.title}`,
      '',
      `- 引擎：${report.provider} (${report.modelName})`,
      `- 覆盖消息数：${report.messageCount}`,
      `- 脱敏状态：${report.maskPii ? '已开启脱敏' : '未脱敏'}`,
      '',
      '## 摘要',
      report.result.summary,
      '',
      '## 重要信息',
      ...report.result.highlights.map((h) => `- **${h.title}**：${h.detail}`),
      '',
      '## 待办事项',
      ...report.result.todos.map(
        (td) =>
          `- [ ] ${td.task}（负责人：${td.assignee ?? '未指定'}，截止：${td.dueDate ?? '未指定'}）`,
      ),
      '',
      '## 链接资源',
      ...report.result.resources.map((r) => `- ${r.url} — ${r.description}`),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `chatflow-analysis-${report.id.slice(0, 8)}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  const conversations = conversationsQuery.data ?? [];
  const reports = reportsQuery.data ?? [];

  const renderCitationButtons = (ids: string[]) => {
    if (!ids.length || !activeReport?.citedMessages) return null;
    return (
      <div className="mt-1.5 flex flex-wrap gap-1.5">
        {ids.map((mid, index) => {
          const msg = activeReport.citedMessages?.[mid];
          if (!msg) return null;
          return (
            <button
              key={mid}
              type="button"
              onClick={() => setHighlightedMessage(msg)}
              className="rounded border bg-muted px-2 py-0.5 text-xs hover:bg-accent"
            >
              引用原文 #{index + 1}（{msg.senderName ?? '未知'}）
            </button>
          );
        })}
      </div>
    );
  };

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">{t('chatflow.analysesTitle')}</h1>
        <p className="text-sm text-muted-foreground">{t('chatflow.analysesDesc')}</p>
      </div>

      <div className="rounded-lg border bg-card p-5 space-y-4">
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">选择会话范围</label>
            <select
              value={conversationId}
              onChange={(e) => {
                setConversationId(e.target.value);
                setScopePreview(null);
                setConsentConfirmed(false);
              }}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="">全部已归档会话</option>
              {conversations.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title} ({c.messageCount ?? 0} 条)
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">分析模板</label>
            <select
              value={templateType}
              onChange={(e) => setTemplateType(e.target.value as AnalysisTemplateType)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {TEMPLATE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">自定义分析补充说明（可选）</label>
          <Input
            placeholder="例如：重点关注发布时间节点与风险项"
            value={customPrompt}
            onChange={(e) => setCustomPrompt(e.target.value)}
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={maskPii}
              onChange={(e) => {
                setMaskPii(e.target.checked);
                setScopePreview(null);
              }}
            />
            <span>分析前自动脱敏手机号、邮箱与身份证号（附件默认不发送）</span>
          </label>
          <Button
            variant="outline"
            size="sm"
            disabled={previewMutation.isPending}
            onClick={() => previewMutation.mutate()}
          >
            <Eye className="mr-1.5 h-4 w-4" />
            {previewMutation.isPending ? '计算范围中…' : '1. 预览发送范围'}
          </Button>
        </div>

        {scopePreview && (
          <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 space-y-3 text-sm">
            <div className="flex items-start gap-2">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <div className="space-y-1">
                <p className="font-medium">
                  待分析范围：{scopePreview.messageCount} 条消息 · 约 {scopePreview.estimatedTokens}{' '}
                  tokens · 引擎：{scopePreview.provider} ({scopePreview.modelName})
                </p>
                <p className="text-xs text-muted-foreground">
                  脱敏：{scopePreview.maskPii ? '已开启' : '未开启'} · 附件：不包含
                </p>
              </div>
            </div>

            {scopePreview.samples.length > 0 && (
              <div className="space-y-1 rounded bg-background/80 p-3 text-xs">
                <p className="font-medium text-muted-foreground">脱敏后样本预览（前 5 条）：</p>
                {scopePreview.samples.map((s) => (
                  <p key={s.id} className="truncate">
                    [{s.rawTime ?? '未知'}] {s.senderName ?? '未知'}：{s.contentPreview}
                  </p>
                ))}
              </div>
            )}

            <label className="flex items-center gap-2 text-sm font-medium">
              <input
                type="checkbox"
                checked={consentConfirmed}
                onChange={(e) => setConsentConfirmed(e.target.checked)}
              />
              <span>我已核对以上消息范围，明确授权执行本次分析</span>
            </label>

            <Button
              disabled={
                !consentConfirmed || scopePreview.messageCount === 0 || createMutation.isPending
              }
              onClick={() => createMutation.mutate()}
            >
              <Sparkles className="mr-2 h-4 w-4" />
              {createMutation.isPending ? '分析生成中…' : '2. 确认授权并生成报告'}
            </Button>
          </div>
        )}

        {createMutation.isError && (
          <p className="text-xs text-destructive">
            分析失败：{(createMutation.error as Error).message}
          </p>
        )}
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="rounded-lg border bg-card p-4 space-y-2">
          <h2 className="text-sm font-medium">历史报告（{reports.length}）</h2>
          {reports.length === 0 ? (
            <p className="text-xs text-muted-foreground">暂无分析报告。</p>
          ) : (
            <div className="space-y-1.5">
              {reports.map((r) => (
                <div
                  key={r.id}
                  className={`flex items-center justify-between rounded border p-2.5 text-sm ${
                    activeReport?.id === r.id ? 'border-primary bg-accent/40' : ''
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => detailMutation.mutate(r.id)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <p className="truncate font-medium">{r.title}</p>
                    <p className="text-xs text-muted-foreground">
                      {r.messageCount} 条 · {r.provider} · {r.status}
                    </p>
                  </button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => deleteMutation.mutate(r.id)}
                    aria-label="删除报告"
                  >
                    <Trash2 className="h-4 w-4 text-destructive" />
                  </Button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-2 space-y-4">
          {!activeReport ? (
            <div className="rounded-lg border bg-card p-6 text-sm text-muted-foreground">
              选择左侧历史报告，或完成上方范围预览与授权后生成新报告。
            </div>
          ) : (
            <div className="rounded-lg border bg-card p-5 space-y-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-lg font-semibold">{activeReport.title}</h2>
                  <p className="text-xs text-muted-foreground">
                    引擎：{activeReport.provider} ({activeReport.modelName}) · 覆盖{' '}
                    {activeReport.messageCount} 条消息
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => handleExportMarkdown(activeReport)}
                >
                  <Download className="mr-1.5 h-3.5 w-3.5" />
                  导出 Markdown
                </Button>
              </div>

              {activeReport.result.warnings?.length > 0 && (
                <div className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-muted-foreground">
                  {activeReport.result.warnings.join(' ')}
                </div>
              )}

              <div className="space-y-1">
                <h3 className="text-sm font-medium">摘要</h3>
                <p className="text-sm leading-relaxed text-muted-foreground">
                  {activeReport.result.summary}
                </p>
              </div>

              {activeReport.result.highlights.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-sm font-medium">重要信息</h3>
                  {activeReport.result.highlights.map((h, i) => (
                    <div key={i} className="rounded border bg-background p-3 text-sm">
                      <p className="font-medium">{h.title}</p>
                      <p className="mt-0.5 text-muted-foreground">{h.detail}</p>
                      {renderCitationButtons(h.messageIds)}
                    </div>
                  ))}
                </div>
              )}

              {activeReport.result.todos.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-sm font-medium">待办线索</h3>
                  {activeReport.result.todos.map((td, i) => (
                    <div key={i} className="rounded border bg-background p-3 text-sm">
                      <p>{td.task}</p>
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        负责人：{td.assignee ?? '未指定（null）'} · 截止：
                        {td.dueDate ?? '未指定（null）'}
                      </p>
                      {renderCitationButtons(td.messageIds)}
                    </div>
                  ))}
                </div>
              )}

              {activeReport.result.resources.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-sm font-medium">链接与资源</h3>
                  {activeReport.result.resources.map((r, i) => (
                    <div key={i} className="rounded border bg-background p-3 text-sm">
                      <a
                        href={r.url}
                        target="_blank"
                        rel="noreferrer"
                        className="break-all font-mono text-xs text-primary underline"
                      >
                        {r.url}
                      </a>
                      <p className="mt-0.5 text-xs text-muted-foreground">{r.description}</p>
                      {renderCitationButtons(r.messageIds)}
                    </div>
                  ))}
                </div>
              )}

              {highlightedMessage && (
                <div className="rounded-lg border border-primary/50 bg-primary/5 p-4 text-sm">
                  <div className="flex items-center justify-between text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">
                      原文证据：{highlightedMessage.senderName ?? '未知发送人'}
                    </span>
                    <span>
                      {highlightedMessage.rawTime ?? '未知时间'} · {highlightedMessage.sourcePath} #
                      {highlightedMessage.sourceOrdinal}
                    </span>
                  </div>
                  <p className="mt-1.5 whitespace-pre-wrap">{highlightedMessage.content}</p>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
