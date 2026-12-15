import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate, useParams } from 'react-router';
import { useTranslation } from 'react-i18next';
import { ArrowLeft, CheckCircle2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { getErrorMessage } from '@/core/http/apiError';
import {
  commitImport,
  getImportPreview,
  listConversations,
} from '@/features/chatflow/api/chatflowApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';

export function ImportPreviewPage() {
  const { t } = useTranslation();
  useDocumentTitle(t('chatflow.previewTitle'));
  const { importId = '' } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [page, setPage] = useState(1);
  const [targetConversationId, setTargetConversationId] = useState('');
  const [conversationTitle, setConversationTitle] = useState('');
  const [skipDuplicates, setSkipDuplicates] = useState(false);

  const previewQuery = useQuery({
    queryKey: ['chatflow', 'import-preview', importId, page],
    queryFn: () => getImportPreview(importId, page, 100),
    enabled: Boolean(importId),
  });

  const conversationsQuery = useQuery({
    queryKey: ['chatflow', 'conversations'],
    queryFn: listConversations,
  });

  const commitMutation = useMutation({
    mutationFn: () =>
      commitImport(importId, {
        conversationId: targetConversationId || undefined,
        conversationTitle: targetConversationId
          ? undefined
          : conversationTitle.trim() || undefined,
        skipDuplicates,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['chatflow', 'imports'] });
      queryClient.invalidateQueries({ queryKey: ['chatflow', 'conversations'] });
      navigate('/archive');
    },
  });

  const data = previewQuery.data;
  const conversations = conversationsQuery.data ?? [];

  if (previewQuery.isLoading) {
    return <p className="text-sm text-muted-foreground">正在加载解析预览…</p>;
  }

  if (!data) {
    return (
      <div className="space-y-3">
        <p role="alert" className="text-sm text-destructive">
          未能加载导入预览。
        </p>
        <Button asChild variant="outline" size="sm">
          <Link to="/imports">返回接收中心</Link>
        </Button>
      </div>
    );
  }

  const { session, detectedConversations, dateRange, messages, adapter } = data;
  const defaultTitle =
    detectedConversations.length === 1 ? detectedConversations[0] : session.title;
  const { pagination } = messages;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Button asChild variant="ghost" size="sm" className="-ml-2 mb-1">
            <Link to="/imports">
              <ArrowLeft className="mr-1 h-4 w-4" />
              返回接收中心
            </Link>
          </Button>
          <h1 className="text-2xl font-semibold tracking-tight">{session.title}</h1>
          <p className="text-xs text-muted-foreground">
            状态：{session.state} · 文件 {session.totalFiles} 个 · 消息 {pagination.total} 条 ·
            重复候选 {session.duplicateCandidates} 条
          </p>
        </div>
      </div>

      {adapter.note && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-muted-foreground">
          <strong className="text-foreground">{adapter.adapter}</strong>：{adapter.note}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-lg border bg-card p-4 text-sm">
          <p className="text-xs text-muted-foreground">识别会话（同名群不自动合并）</p>
          <p className="mt-1 font-medium">
            {detectedConversations.length > 0 ? detectedConversations.join('、') : '未识别，需人工填写'}
          </p>
        </div>
        <div className="rounded-lg border bg-card p-4 text-sm">
          <p className="text-xs text-muted-foreground">时间范围</p>
          <p className="mt-1 font-mono text-xs">
            {dateRange.from ?? '未知'} → {dateRange.to ?? '未知'}
          </p>
        </div>
        <div className="rounded-lg border bg-card p-4 text-sm">
          <p className="text-xs text-muted-foreground">告警数</p>
          <p className="mt-1 font-medium">{session.warnings.length} 条</p>
        </div>
      </div>

      {session.state !== 'COMMITTED' && (
        <div className="rounded-lg border bg-card p-5 space-y-3">
          <h2 className="font-medium">人工确认来源并归档</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <label className="text-xs text-muted-foreground">归档目标会话</label>
              <select
                value={targetConversationId}
                onChange={(e) => setTargetConversationId(e.target.value)}
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              >
                <option value="">新建会话</option>
                {conversations.map((conv) => (
                  <option key={conv.id} value={conv.id}>
                    {conv.title} ({conv.messageCount ?? 0} 条)
                  </option>
                ))}
              </select>
            </div>
            {!targetConversationId && (
              <div className="space-y-1">
                <label className="text-xs text-muted-foreground">确认会话/群聊名称</label>
                <Input
                  placeholder={defaultTitle}
                  value={conversationTitle}
                  onChange={(e) => setConversationTitle(e.target.value)}
                />
              </div>
            )}
            <label className="flex items-center gap-2 self-end pb-2 text-sm sm:col-span-2">
              <input
                type="checkbox"
                checked={skipDuplicates}
                onChange={(e) => setSkipDuplicates(e.target.checked)}
              />
              <span>跳过标记为重复候选的消息（不勾选则全部保留）</span>
            </label>
          </div>
          {commitMutation.isError && (
            <p role="alert" className="text-xs text-destructive">
              归档失败：{getErrorMessage(commitMutation.error, '请稍后重试')}
            </p>
          )}
          <Button disabled={commitMutation.isPending} onClick={() => commitMutation.mutate()}>
            <CheckCircle2 className="mr-2 h-4 w-4" />
            {commitMutation.isPending ? '归档中…' : '确认归档到聊天库'}
          </Button>
        </div>
      )}

      <div className="rounded-lg border bg-card p-5 space-y-3">
        <h2 className="font-medium">
          消息预览（当前显示 {messages.items.length} / {pagination.total} 条）
        </h2>
        <div className="space-y-2">
          {messages.items.map((msg) => (
            <div
              key={`${msg.artifactId ?? ''}-${msg.sourcePath}-${msg.sourceOrdinal}`}
              className="rounded border bg-background p-3 text-sm"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <span className="font-medium text-foreground">
                  {msg.senderName ?? '未知发送人'}
                  {msg.isDuplicateCandidate && (
                    <span className="ml-2 rounded bg-amber-500/20 px-1.5 py-0.5 text-amber-700">
                      重复候选
                    </span>
                  )}
                </span>
                <span>
                  {msg.rawTime ?? '未知时间'} ({msg.timePrecision}) · {msg.sourcePath} #
                  {msg.sourceOrdinal}
                </span>
              </div>
              <p className="mt-1 whitespace-pre-wrap">{msg.content}</p>
              {msg.warnings.length > 0 && (
                <p className="mt-1 text-xs text-amber-600">Warnings: {msg.warnings.join(', ')}</p>
              )}
            </div>
          ))}
        </div>

        {pagination.totalPages > 1 && (
          <div className="flex items-center justify-between border-t pt-3 text-xs text-muted-foreground">
            <span>
              第 {page} / {pagination.totalPages} 页
            </span>
            <div className="flex items-center gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
              >
                上一页
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={page >= pagination.totalPages}
                onClick={() => setPage((p) => Math.min(pagination.totalPages, p + 1))}
              >
                下一页
              </Button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
