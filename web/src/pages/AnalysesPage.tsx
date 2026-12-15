import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Download, Eye, RotateCcw, ShieldAlert, Sparkles, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { getErrorMessage } from '@/core/http/apiError';
import {
  createAnalysis,
  deleteAnalysis,
  getAnalysis,
  getUserSettings,
  listAnalyses,
  listConversations,
  previewAnalysisScope,
  retryAnalysis,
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

/** 仅允许 http/https 外链，阻止 javascript:/data: 等协议导致的 XSS。 */
export function getSafeExternalUrl(url: string): string | null {
  try {
    const parsed = new URL(url);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

export function AnalysesPage() {
  const { t } = useTranslation();
  useDocumentTitle(t('nav.analyses'));
  const queryClient = useQueryClient();

  const [conversationId, setConversationId] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [templateType, setTemplateType] = useState<AnalysisTemplateType>('daily_brief');
  const [customPrompt, setCustomPrompt] = useState('');
  const [maskPiiOverride, setMaskPiiOverride] = useState<boolean | null>(null);
  const [consentConfirmed, setConsentConfirmed] = useState(false);
  const [scopePreview, setScopePreview] = useState<AnalysisScopePreview | null>(null);
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [pendingDeleteReport, setPendingDeleteReport] = useState<AnalysisReport | null>(null);
  const [highlightedMessage, setHighlightedMessage] = useState<ParsedMessage | null>(null);

  const settingsQuery = useQuery({
    queryKey: ['chatflow', 'settings'],
    queryFn: getUserSettings,
  });

  const maskPii = maskPiiOverride ?? settingsQuery.data?.defaultMaskPii ?? true;

  const conversationsQuery = useQuery({
    queryKey: ['chatflow', 'conversations'],
    queryFn: listConversations,
  });

  const reportsQuery = useQuery({
    queryKey: ['chatflow', 'analyses'],
    queryFn: listAnalyses,
  });

  const detailQuery = useQuery({
    queryKey: ['chatflow', 'analysis', selectedReportId],
    queryFn: () => getAnalysis(selectedReportId!),
    enabled: Boolean(selectedReportId),
  });

  const previewMutation = useMutation({
    mutationFn: () =>
      previewAnalysisScope({
        conversationId: conversationId || undefined,
        dateFrom: dateFrom || undefined,
        dateTo: dateTo || undefined,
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
        dateFrom: dateFrom || undefined,
        dateTo: dateTo || undefined,
        templateType,
        customPrompt: customPrompt.trim() || undefined,
        maskPii,
        consentConfirmed,
      }),
    onSuccess: (report) => {
      setSelectedReportId(report.id);
      queryClient.setQueryData(['chatflow', 'analysis', report.id], report);
      setHighlightedMessage(null);
      setConsentConfirmed(false);
      queryClient.invalidateQueries({ queryKey: ['chatflow', 'analyses'] });
    },
  });

  const retryMutation = useMutation({
    mutationFn: (id: string) => retryAnalysis(id),
    onSuccess: (report) => {
      setSelectedReportId(report.id);
      queryClient.setQueryData(['chatflow', 'analysis', report.id], report);
      setHighlightedMessage(null);
      queryClient.invalidateQueries({ queryKey: ['chatflow', 'analyses'] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteAnalysis,
    onSuccess: (_res, deletedId) => {
      setPendingDeleteReport(null);
      if (selectedReportId === deletedId) {
        setSelectedReportId(null);
        setHighlightedMessage(null);
      }
      queryClient.removeQueries({ queryKey: ['chatflow', 'analysis', deletedId] });
      queryClient.invalidateQueries({ queryKey: ['chatflow', 'analyses'] });
    },
  });

  const activeReport = detailQuery.data ?? null;
  const activeSummary = activeReport?.result?.summary ?? '';
  const activeHighlights = activeReport?.result?.highlights ?? [];
  const activeTodos = activeReport?.result?.todos ?? [];
  const activeResources = activeReport?.result?.resources ?? [];
  const activeWarnings = activeReport?.result?.warnings ?? [];

  const handleExportMarkdown = (report: AnalysisReport) => {
    const highlights = report.result?.highlights ?? [];
    const todos = report.result?.todos ?? [];
    const resources = report.result?.resources ?? [];
    const summary = report.result?.summary ?? '';

    const lines = [
      `# ${report.title}`,
      '',
      `- 引擎：${report.provider} (${report.modelName})`,
      `- 覆盖消息数：${report.messageCount}`,
      `- 脱敏状态：${report.maskPii ? '已开启脱敏' : '未脱敏'}`,
      '',
      '## 摘要',
      summary,
      '',
      '## 重要信息',
      ...highlights.map((h) => `- **${h.title}**：${h.detail}`),
      '',
      '## 待办事项',
      ...todos.map(
        (td) =>
          `- [ ] ${td.task}（负责人：${td.assignee ?? '未指定'}，截止：${td.dueDate ?? '未指定'}）`,
      ),
      '',
      '## 链接资源',
      ...resources.map((r) => `- ${r.url} — ${r.description}`),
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
              onChange={(e) => {
                setTemplateType(e.target.value as AnalysisTemplateType);
                setConsentConfirmed(false);
              }}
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

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">开始日期（可选）</label>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => {
                setDateFrom(e.target.value);
                setScopePreview(null);
                setConsentConfirmed(false);
              }}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">结束日期（可选）</label>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => {
                setDateTo(e.target.value);
                setScopePreview(null);
                setConsentConfirmed(false);
              }}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            />
          </div>
        </div>

        <div className="space-y-1">
          <label className="text-xs text-muted-foreground">自定义分析补充说明（可选）</label>
          <Input
            placeholder="例如：重点关注发布时间节点与风险项"
            value={customPrompt}
            onChange={(e) => {
              setCustomPrompt(e.target.value);
              setConsentConfirmed(false);
            }}
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={maskPii}
              onChange={(e) => {
                setMaskPiiOverride(e.target.checked);
                setScopePreview(null);
                setConsentConfirmed(false);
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

        {previewMutation.isError && (
          <div
            role="alert"
            className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
          >
            范围预览失败：{getErrorMessage(previewMutation.error, '请稍后重试')}
          </div>
        )}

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
                {scopePreview.truncated && (
                  <p role="alert" className="text-xs font-medium text-amber-700">
                    共匹配 {scopePreview.totalMatching ?? scopePreview.messageCount}{' '}
                    条，本次分析上限为 {scopePreview.messageCount} 条
                  </p>
                )}
              </div>
            </div>

            {scopePreview.samples.length > 0 && (
              <div className="space-y-1 rounded bg-background/80 p-3 text-xs">
                <p className="font-medium text-muted-foreground">
                  {scopePreview.maskPii
                    ? '脱敏后样本预览（前 5 条）：'
                    : '原始样本预览（未脱敏，前 5 条）：'}
                </p>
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
          <div
            role="alert"
            className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
          >
            分析失败：{getErrorMessage(createMutation.error, '请稍后重试')}
          </div>
        )}
      </div>

      {deleteMutation.isError && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
        >
          删除报告失败：{getErrorMessage(deleteMutation.error, '请稍后重试')}
        </div>
      )}

      {retryMutation.isError && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
        >
          重试分析失败：{getErrorMessage(retryMutation.error, '请稍后重试')}
        </div>
      )}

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
                    selectedReportId === r.id ? 'border-primary bg-accent/40' : ''
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedReportId(r.id);
                      setHighlightedMessage(null);
                    }}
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
                    disabled={deleteMutation.isPending}
                    onClick={() => setPendingDeleteReport(r)}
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
          {detailQuery.isError ? (
            <div
              role="alert"
              className="rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
            >
              加载报告详情失败：{getErrorMessage(detailQuery.error, '请稍后重试')}
            </div>
          ) : detailQuery.isLoading ? (
            <div className="rounded-lg border bg-card p-6 text-sm text-muted-foreground">
              正在加载分析报告…
            </div>
          ) : !activeReport ? (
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
                    {activeReport.messageCount} 条消息 · 状态：{activeReport.status}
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

              {activeReport.status === 'FAILED' && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
                >
                  <span>分析执行失败：{activeReport.errorMessage || '未知错误'}</span>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={retryMutation.isPending}
                    onClick={() => retryMutation.mutate(activeReport.id)}
                  >
                    <RotateCcw className="mr-1.5 h-3.5 w-3.5" />
                    {retryMutation.isPending ? '重试中…' : '重试分析'}
                  </Button>
                </div>
              )}

              {activeReport.status === 'PENDING' && (
                <div className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-muted-foreground">
                  分析报告正在生成中，请稍候刷新查看结果。
                </div>
              )}

              {activeWarnings.length > 0 && (
                <div className="rounded border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-muted-foreground">
                  {activeWarnings.join(' ')}
                </div>
              )}

              {activeSummary && (
                <div className="space-y-1">
                  <h3 className="text-sm font-medium">摘要</h3>
                  <p className="text-sm leading-relaxed text-muted-foreground">{activeSummary}</p>
                </div>
              )}

              {activeHighlights.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-sm font-medium">重要信息</h3>
                  {activeHighlights.map((h, i) => (
                    <div key={i} className="rounded border bg-background p-3 text-sm">
                      <p className="font-medium">{h.title}</p>
                      <p className="mt-0.5 text-muted-foreground">{h.detail}</p>
                      {renderCitationButtons(h.messageIds)}
                    </div>
                  ))}
                </div>
              )}

              {activeTodos.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-sm font-medium">待办线索</h3>
                  {activeTodos.map((td, i) => (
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

              {activeResources.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-sm font-medium">链接与资源</h3>
                  {activeResources.map((r, i) => {
                    const safeUrl = getSafeExternalUrl(r.url);
                    return (
                      <div key={i} className="rounded border bg-background p-3 text-sm">
                        {safeUrl ? (
                          <a
                            href={safeUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="break-all font-mono text-xs text-primary underline"
                          >
                            {r.url}
                          </a>
                        ) : (
                          <span className="break-all font-mono text-xs text-muted-foreground">
                            {r.url}
                          </span>
                        )}
                        <p className="mt-0.5 text-xs text-muted-foreground">{r.description}</p>
                        {renderCitationButtons(r.messageIds)}
                      </div>
                    );
                  })}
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

      <Dialog
        open={Boolean(pendingDeleteReport)}
        onOpenChange={(open) => {
          if (!open && !deleteMutation.isPending) {
            setPendingDeleteReport(null);
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>确认删除分析报告</DialogTitle>
            <DialogDescription>
              确定要永久删除报告「{pendingDeleteReport?.title}」吗？此操作无法撤销。
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              disabled={deleteMutation.isPending}
              onClick={() => setPendingDeleteReport(null)}
            >
              取消
            </Button>
            <Button
              variant="destructive"
              disabled={deleteMutation.isPending || !pendingDeleteReport}
              onClick={() => pendingDeleteReport && deleteMutation.mutate(pendingDeleteReport.id)}
            >
              {deleteMutation.isPending ? '删除中…' : '确认删除'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
