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
    return <p className="text-sm text-muted-foreground">加载中…</p>;
  }

  if (!data) {
    return (
      <div className="space-y-3">
        <p role="alert" className="text-sm text-destructive">
          未能加载导入预览
        </p>
        <Button asChild variant="outline" size="sm">
          <Link to="/imports">返回接收中心</Link>
        </Button>
      </div>
    );
  }

  const { session, detectedConversations, dateRange, messages } = data;
  const defaultTitle =
    detectedConversations.length === 1 ? detectedConversations[0] : session.title;
  const { pagination } = messages;

  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <Button asChild variant="ghost" size="sm" className="-ml-2 h-8">
          <Link to="/imports">
            <ArrowLeft className="mr-1 h-4 w-4" />
            返回
          </Link>
        </Button>
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h1 className="text-xl font-semibold tracking-tight">{session.title}</h1>
          <span className="text-xs text-muted-foreground">
            {session.totalFiles} 文件 · {pagination.total} 条消息
            {dateRange.from && ` · ${dateRange.from} ~ ${dateRange.to ?? ''}`}
            {session.warnings.length > 0 && ` · ${session.warnings.length} 条告警`}
          </span>
        </div>
      </div>

      {session.state !== 'COMMITTED' && (
        <div className="rounded-xl border bg-card p-4 space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <select
              aria-label="目标会话"
              value={targetConversationId}
              onChange={(e) => setTargetConversationId(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              <option value="">新建会话</option>
              {conversations.map((conv) => (
                <option key={conv.id} value={conv.id}>
                  合并到：{conv.title} ({conv.messageCount ?? 0} 条)
                </option>
              ))}
            </select>
            {!targetConversationId && (
              <Input
                placeholder={defaultTitle}
                value={conversationTitle}
                onChange={(e) => setConversationTitle(e.target.value)}
              />
            )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-sm text-muted-foreground">
              <input
                type="checkbox"
                checked={skipDuplicates}
                onChange={(e) => setSkipDuplicates(e.target.checked)}
              />
              <span>跳过重复消息</span>
            </label>
            <Button size="sm" disabled={commitMutation.isPending} onClick={() => commitMutation.mutate()}>
              <CheckCircle2 className="mr-1.5 h-4 w-4" />
              {commitMutation.isPending ? '归档中…' : '确认归档'}
            </Button>
          </div>
          {commitMutation.isError && (
            <p role="alert" className="text-xs text-destructive">
              归档失败：{getErrorMessage(commitMutation.error, '请稍后重试')}
            </p>
          )}
        </div>
      )}

      <div className="rounded-xl border bg-card">
        <div className="flex items-center justify-between border-b px-4 py-3 text-sm">
          <span className="font-medium">消息预览</span>
          <span className="text-xs text-muted-foreground">
            {messages.items.length} / {pagination.total} 条
          </span>
        </div>
        <div className="divide-y">
          {messages.items.map((msg) => (
            <div
              key={`${msg.artifactId ?? ''}-${msg.sourcePath}-${msg.sourceOrdinal}`}
              className="px-4 py-3 text-sm"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <span className="font-medium text-foreground">
                  {msg.senderName ?? '未知'}
                  {msg.isDuplicateCandidate && (
                    <span className="ml-2 rounded bg-muted px-1.5 py-0.5 text-muted-foreground">
                      重复
                    </span>
                  )}
                </span>
                <span>{msg.rawTime ?? ''}</span>
              </div>
              <p className="mt-1 whitespace-pre-wrap">{msg.content}</p>
            </div>
          ))}
        </div>

        {pagination.totalPages > 1 && (
          <div className="flex items-center justify-between border-t px-4 py-3 text-xs text-muted-foreground">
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
