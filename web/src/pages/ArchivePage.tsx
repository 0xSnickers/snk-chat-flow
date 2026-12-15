import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Download, Search } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { getErrorMessage } from '@/core/http/apiError';
import {
  downloadArchiveExport,
  listConversations,
  listMessages,
} from '@/features/chatflow/api/chatflowApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';

export function ArchivePage() {
  const { t } = useTranslation();
  useDocumentTitle(t('nav.archive'));

  const [selectedConversationId, setSelectedConversationId] = useState<string>('');
  const [searchInput, setSearchInput] = useState('');
  const [appliedQuery, setAppliedQuery] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [page, setPage] = useState(1);
  const [exportError, setExportError] = useState('');

  const conversationsQuery = useQuery({
    queryKey: ['chatflow', 'conversations'],
    queryFn: listConversations,
  });

  const messagesQuery = useQuery({
    queryKey: ['chatflow', 'messages', selectedConversationId, appliedQuery, dateFrom, dateTo, page],
    queryFn: () =>
      listMessages({
        conversationId: selectedConversationId || undefined,
        query: appliedQuery || undefined,
        from: dateFrom || undefined,
        to: dateTo || undefined,
        page,
        limit: 100,
      }),
  });

  const conversations = conversationsQuery.data ?? [];
  const messages = messagesQuery.data?.items ?? [];
  const pagination = messagesQuery.data?.pagination;

  const handleSelectConversation = (id: string) => {
    setSelectedConversationId(id);
    setPage(1);
  };

  const handleApplySearch = () => {
    setAppliedQuery(searchInput.trim());
    setPage(1);
  };

  const handleDateFromChange = (value: string) => {
    setDateFrom(value);
    setPage(1);
  };

  const handleDateToChange = (value: string) => {
    setDateTo(value);
    setPage(1);
  };

  const handleExport = async (fmt: 'json' | 'markdown' | 'txt') => {
    setExportError('');
    try {
      await downloadArchiveExport(fmt, {
        conversationId: selectedConversationId || undefined,
        query: appliedQuery || undefined,
        from: dateFrom || undefined,
        to: dateTo || undefined,
      });
    } catch (err) {
      setExportError(getErrorMessage(err, '导出失败，请稍后重试'));
    }
  };

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">{t('chatflow.archiveTitle')}</h1>
        <p className="text-sm text-muted-foreground">{t('chatflow.archiveDesc')}</p>
      </div>

      <div className="grid gap-4 lg:grid-cols-4">
        <aside className="rounded-lg border bg-card p-4 space-y-2">
          <h2 className="text-sm font-medium">会话列表（{conversations.length}）</h2>
          <button
            type="button"
            onClick={() => handleSelectConversation('')}
            className={`w-full rounded px-2.5 py-1.5 text-left text-sm ${
              selectedConversationId === '' ? 'bg-accent font-medium' : 'hover:bg-accent/50'
            }`}
          >
            全部会话
          </button>
          {conversations.map((conv) => (
            <button
              key={conv.id}
              type="button"
              onClick={() => handleSelectConversation(conv.id)}
              className={`flex w-full items-center justify-between rounded px-2.5 py-1.5 text-left text-sm ${
                selectedConversationId === conv.id ? 'bg-accent font-medium' : 'hover:bg-accent/50'
              }`}
            >
              <span className="truncate">{conv.title}</span>
              <span className="ml-2 text-xs text-muted-foreground">{conv.messageCount ?? 0}</span>
            </button>
          ))}
        </aside>

        <section className="lg:col-span-3 space-y-4">
          <div className="space-y-3 rounded-lg border bg-card p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-1 gap-2 min-w-[220px]">
                <Input
                  placeholder="搜索发送人或正文关键字…"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && handleApplySearch()}
                />
                <Button size="sm" variant="outline" onClick={handleApplySearch}>
                  <Search className="mr-1 h-4 w-4" />
                  检索
                </Button>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <Button size="sm" variant="outline" onClick={() => handleExport('json')}>
                  <Download className="mr-1 h-3.5 w-3.5" />
                  JSON
                </Button>
                <Button size="sm" variant="outline" onClick={() => handleExport('markdown')}>
                  <Download className="mr-1 h-3.5 w-3.5" />
                  Markdown
                </Button>
                <Button size="sm" variant="outline" onClick={() => handleExport('txt')}>
                  <Download className="mr-1 h-3.5 w-3.5" />
                  TXT
                </Button>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <span>开始日期</span>
                <input
                  type="date"
                  value={dateFrom}
                  onChange={(e) => handleDateFromChange(e.target.value)}
                  className="rounded-md border bg-background px-2.5 py-1.5 text-sm text-foreground"
                />
              </label>
              <label className="flex items-center gap-2 text-xs text-muted-foreground">
                <span>结束日期</span>
                <input
                  type="date"
                  value={dateTo}
                  onChange={(e) => handleDateToChange(e.target.value)}
                  className="rounded-md border bg-background px-2.5 py-1.5 text-sm text-foreground"
                />
              </label>
              {(dateFrom || dateTo) && (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => {
                    setDateFrom('');
                    setDateTo('');
                    setPage(1);
                  }}
                >
                  清空日期
                </Button>
              )}
            </div>
          </div>

          {exportError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-xs text-destructive"
            >
              导出失败：{exportError}
            </div>
          )}

          <div className="rounded-lg border bg-card p-4 space-y-2">
            {messagesQuery.isLoading ? (
              <p className="text-sm text-muted-foreground">正在加载消息…</p>
            ) : messages.length === 0 ? (
              <p className="text-sm text-muted-foreground">暂无符合条件的已归档消息。</p>
            ) : (
              messages.map((msg) => (
                <div key={msg.id} className="rounded border bg-background p-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                    <span className="font-medium text-foreground">
                      {msg.senderName ?? '未知发送人'}
                      {msg.conversationTitle ? ` · ${msg.conversationTitle}` : ''}
                    </span>
                    <span>
                      {msg.rawTime ?? msg.timestamp ?? '未知时间'} · {msg.sourcePath} #
                      {msg.sourceOrdinal}
                    </span>
                  </div>
                  <p className="mt-1 whitespace-pre-wrap">{msg.content}</p>
                  {msg.warnings.length > 0 && (
                    <p className="mt-1 text-xs text-amber-600">
                      Warnings: {msg.warnings.join(', ')}
                    </p>
                  )}
                </div>
              ))
            )}

            {pagination && pagination.totalPages > 1 && (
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
        </section>
      </div>
    </div>
  );
}
