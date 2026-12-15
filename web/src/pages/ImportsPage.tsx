import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { FolderSync, Plus, RefreshCw, Trash2, Upload } from 'lucide-react';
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
  cancelImport,
  createImportSession,
  deleteImport,
  listImports,
  retryImport,
  subscribeImportEvents,
  triggerInboxReconcile,
  uploadImportFiles,
} from '@/features/chatflow/api/chatflowApi';
import type { ImportSession, ReconcileReport } from '@/features/chatflow/types';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';

const STATE_LABELS: Record<string, { label: string; className: string }> = {
  CREATED: { label: '待上传', className: 'bg-muted text-muted-foreground' },
  RECEIVING: { label: '接收中', className: 'bg-muted text-foreground' },
  STORED: { label: '已存储', className: 'bg-muted text-foreground' },
  VALIDATING: { label: '校验中', className: 'bg-muted text-foreground' },
  PARSING: { label: '解析中', className: 'bg-muted text-foreground' },
  REVIEW_REQUIRED: { label: '待确认', className: 'bg-primary/15 text-primary' },
  COMMITTED: { label: '已归档', className: 'bg-secondary text-secondary-foreground' },
  FAILED: { label: '失败', className: 'bg-destructive/15 text-destructive' },
  CANCELLED: { label: '已取消', className: 'bg-muted text-muted-foreground' },
};

export function ImportsPage() {
  const { t } = useTranslation();
  useDocumentTitle(t('nav.imports'));
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [page, setPage] = useState(1);
  const [showManualUpload, setShowManualUpload] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [activeImportId, setActiveImportId] = useState<string>('');
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [reconcileResult, setReconcileResult] = useState<ReconcileReport | null>(null);
  const [pendingDeleteSession, setPendingDeleteSession] = useState<ImportSession | null>(null);

  const importsQuery = useQuery({
    queryKey: ['chatflow', 'imports', page],
    queryFn: () => listImports(page, 50),
  });

  useEffect(() => {
    return subscribeImportEvents(() => {
      void queryClient.invalidateQueries({ queryKey: ['chatflow', 'imports'] });
    });
  }, [queryClient]);

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['chatflow', 'imports'] });

  const createMutation = useMutation({
    mutationFn: (title: string) => createImportSession(title),
    onSuccess: (created) => {
      setNewTitle('');
      setActiveImportId(created.id);
      invalidate();
    },
  });

  const uploadMutation = useMutation({
    mutationFn: ({ importId, files }: { importId: string; files: File[] }) =>
      uploadImportFiles(importId, files),
    onSuccess: () => {
      setSelectedFiles([]);
      if (fileInputRef.current) {
        fileInputRef.current.value = '';
      }
      invalidate();
    },
  });

  const reconcileMutation = useMutation({
    mutationFn: () => triggerInboxReconcile(activeImportId || undefined),
    onSuccess: (report) => {
      setReconcileResult(report);
      invalidate();
    },
  });

  const cancelMutation = useMutation({ mutationFn: cancelImport, onSuccess: invalidate });
  const retryMutation = useMutation({ mutationFn: retryImport, onSuccess: invalidate });
  const deleteMutation = useMutation({
    mutationFn: deleteImport,
    onSuccess: (_res, deletedId) => {
      setPendingDeleteSession(null);
      if (activeImportId === deletedId) {
        setActiveImportId('');
      }
      invalidate();
    },
  });

  const sessions = importsQuery.data?.items ?? [];
  const pagination = importsQuery.data?.pagination;
  const uploadableSessions = sessions.filter(
    (s) => s.state !== 'COMMITTED' && s.state !== 'CANCELLED',
  );

  const handleFilesChange = (e: ChangeEvent<HTMLInputElement>) => {
    setSelectedFiles(e.target.files ? Array.from(e.target.files) : []);
  };

  const handleUpload = async () => {
    if (selectedFiles.length === 0) return;
    let targetId = activeImportId;
    if (!targetId) {
      const created = await createMutation.mutateAsync(
        newTitle.trim() || selectedFiles[0]?.name || '手动导入',
      );
      targetId = created.id;
    }
    uploadMutation.mutate({ importId: targetId, files: selectedFiles });
  };

  const rowActionPending =
    cancelMutation.isPending || retryMutation.isPending || deleteMutation.isPending;

  const actionError =
    (createMutation.isError && getErrorMessage(createMutation.error, '创建失败')) ||
    (uploadMutation.isError && getErrorMessage(uploadMutation.error, '上传失败')) ||
    (reconcileMutation.isError && getErrorMessage(reconcileMutation.error, '扫描失败')) ||
    (cancelMutation.isError && getErrorMessage(cancelMutation.error, '取消失败')) ||
    (retryMutation.isError && getErrorMessage(retryMutation.error, '重试失败')) ||
    (deleteMutation.isError && getErrorMessage(deleteMutation.error, '删除失败')) ||
    '';

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold tracking-tight">{t('chatflow.importsTitle')}</h1>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            disabled={reconcileMutation.isPending}
            onClick={() => reconcileMutation.mutate()}
          >
            <FolderSync className="mr-1.5 h-4 w-4" />
            {reconcileMutation.isPending ? '扫描中…' : '扫描 Inbox'}
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => setShowManualUpload((v) => !v)}
          >
            <Upload className="mr-1.5 h-4 w-4" />
            手动上传
          </Button>
          <Button size="sm" variant="ghost" onClick={() => importsQuery.refetch()} aria-label="刷新">
            <RefreshCw className="h-4 w-4" />
          </Button>
        </div>
      </div>

      {reconcileResult && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/50 px-3.5 py-2 text-xs text-muted-foreground">
          <span>
            扫描 {reconcileResult.scanned} 项 · 新增 {reconcileResult.ingested.length} · 已导入{' '}
            {reconcileResult.skippedAlreadyImported.length}
            {reconcileResult.skippedUnstable.length > 0 &&
              ` · 写入中 ${reconcileResult.skippedUnstable.length}`}
            {reconcileResult.failed.length > 0 && ` · 失败 ${reconcileResult.failed.length}`}
          </span>
          <button
            type="button"
            className="hover:text-foreground"
            onClick={() => setReconcileResult(null)}
          >
            关闭
          </button>
        </div>
      )}

      {actionError && (
        <div
          role="alert"
          className="rounded-lg border border-destructive/40 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive"
        >
          {actionError}
        </div>
      )}

      {showManualUpload && (
        <div className="rounded-xl border bg-card p-4 space-y-3">
          <div className="grid gap-2.5 sm:grid-cols-2">
            <Input
              placeholder="批次名称（可选，留空自动命名）"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
            />
            {uploadableSessions.length > 0 && (
              <select
                value={activeImportId}
                onChange={(e) => setActiveImportId(e.target.value)}
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              >
                <option value="">新建导入任务</option>
                {uploadableSessions.map((s) => (
                  <option key={s.id} value={s.id}>
                    追加到：{s.title}
                  </option>
                ))}
              </select>
            )}
          </div>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <input
              ref={fileInputRef}
              type="file"
              multiple
              accept=".zip,.txt,.json"
              onChange={handleFilesChange}
              className="block w-full text-sm file:mr-3 file:rounded-md file:border file:border-input file:bg-background file:px-3 file:py-1.5 file:text-sm"
            />
            <Button
              size="sm"
              disabled={selectedFiles.length === 0 || uploadMutation.isPending || createMutation.isPending}
              onClick={() => void handleUpload()}
            >
              <Plus className="mr-1 h-4 w-4" />
              {uploadMutation.isPending ? '上传中…' : `上传 (${selectedFiles.length})`}
            </Button>
          </div>
        </div>
      )}

      <div className="rounded-xl border bg-card">
        <div className="flex items-center justify-between border-b px-4 py-3 text-sm">
          <span className="font-medium">导入记录</span>
          <span className="text-xs text-muted-foreground">共 {pagination?.total ?? sessions.length} 条</span>
        </div>

        {sessions.length === 0 ? (
          <div className="p-8 text-center text-sm text-muted-foreground">
            暂无导入记录，可通过 LocalSend 发送或点击右上角手动上传
          </div>
        ) : (
          <div className="divide-y">
            {sessions.map((session) => {
              const badge = STATE_LABELS[session.state] ?? {
                label: session.state,
                className: 'bg-muted text-muted-foreground',
              };
              return (
                <div
                  key={session.id}
                  className="flex flex-col gap-2.5 px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate font-medium text-sm">{session.title}</span>
                      <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${badge.className}`}>
                        {badge.label}
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {session.totalFiles} 文件 · {session.processedMessages} 条消息
                      {session.duplicateCandidates > 0 && ` · ${session.duplicateCandidates} 条重复候选`}
                    </p>
                    {session.errorMessage && (
                      <p className="text-xs text-destructive">{session.errorMessage}</p>
                    )}
                  </div>

                  <div className="flex shrink-0 items-center gap-1.5">
                    {(session.state === 'REVIEW_REQUIRED' || session.state === 'COMMITTED') && (
                      <Button
                        asChild
                        size="sm"
                        variant={session.state === 'REVIEW_REQUIRED' ? 'default' : 'outline'}
                      >
                        <Link to={`/imports/${session.id}/preview`}>
                          {session.state === 'COMMITTED' ? '查看' : '预览归档'}
                        </Link>
                      </Button>
                    )}
                    {(session.state === 'FAILED' || session.state === 'CANCELLED') && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={rowActionPending}
                        onClick={() => retryMutation.mutate(session.id)}
                      >
                        重试
                      </Button>
                    )}
                    {session.state !== 'COMMITTED' && session.state !== 'CANCELLED' && (
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={rowActionPending}
                        onClick={() => cancelMutation.mutate(session.id)}
                      >
                        取消
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={rowActionPending}
                      onClick={() => setPendingDeleteSession(session)}
                      aria-label="删除任务"
                    >
                      <Trash2 className="h-4 w-4 text-muted-foreground hover:text-destructive" />
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {pagination && pagination.totalPages > 1 && (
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

      <Dialog
        open={Boolean(pendingDeleteSession)}
        onOpenChange={(open) => {
          if (!open && !deleteMutation.isPending) {
            setPendingDeleteSession(null);
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>删除导入任务</DialogTitle>
            <DialogDescription>
              确认删除「{pendingDeleteSession?.title}」及其暂存记录？此操作不可撤销。
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              variant="outline"
              disabled={deleteMutation.isPending}
              onClick={() => setPendingDeleteSession(null)}
            >
              取消
            </Button>
            <Button
              variant="destructive"
              disabled={deleteMutation.isPending || !pendingDeleteSession}
              onClick={() => pendingDeleteSession && deleteMutation.mutate(pendingDeleteSession.id)}
            >
              {deleteMutation.isPending ? '删除中…' : '确认删除'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
