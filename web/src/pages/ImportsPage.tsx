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

export function ImportsPage() {
  const { t } = useTranslation();
  useDocumentTitle(t('nav.imports'));
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [page, setPage] = useState(1);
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

  const rowActionPending =
    cancelMutation.isPending || retryMutation.isPending || deleteMutation.isPending;

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">{t('chatflow.importsTitle')}</h1>
        <p className="text-sm text-muted-foreground">{t('chatflow.importsDesc')}</p>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="rounded-lg border bg-card p-5 space-y-3">
          <h2 className="font-medium">1. 创建或选择导入任务</h2>
          <div className="flex gap-2">
            <Input
              placeholder="输入批次名称，例如：研发群 2026-12-15"
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
            />
            <Button
              disabled={createMutation.isPending}
              onClick={() => createMutation.mutate(newTitle.trim() || '局域网导入批次')}
            >
              <Plus className="mr-1 h-4 w-4" />
              新建任务
            </Button>
          </div>
          {createMutation.isError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive"
            >
              创建任务失败：{getErrorMessage(createMutation.error, '请稍后重试')}
            </div>
          )}
          {uploadableSessions.length > 0 && (
            <div className="space-y-1">
              <label className="text-xs text-muted-foreground">当前上传目标任务</label>
              <select
                value={activeImportId}
                onChange={(e) => setActiveImportId(e.target.value)}
                className="w-full rounded-md border bg-background px-3 py-2 text-sm"
              >
                <option value="">自动新建任务（对账扫描时）</option>
                {uploadableSessions.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.title} [{s.state}]
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        <div className="rounded-lg border bg-card p-5 space-y-3">
          <h2 className="font-medium">2. 上传文件或扫描 LocalSend Inbox</h2>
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
              disabled={!activeImportId || selectedFiles.length === 0 || uploadMutation.isPending}
              onClick={() =>
                activeImportId &&
                uploadMutation.mutate({ importId: activeImportId, files: selectedFiles })
              }
            >
              <Upload className="mr-1 h-4 w-4" />
              上传 ({selectedFiles.length})
            </Button>
          </div>
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <Button
              size="sm"
              variant="outline"
              disabled={reconcileMutation.isPending}
              onClick={() => reconcileMutation.mutate()}
            >
              <FolderSync className="mr-1 h-4 w-4" />
              {reconcileMutation.isPending ? '扫描中…' : '扫描宿主机 Inbox 目录'}
            </Button>
            <span className="text-xs text-muted-foreground">只读扫描，不会删除 LocalSend 原文件</span>
          </div>
          {uploadMutation.isError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive"
            >
              上传失败：{getErrorMessage(uploadMutation.error, '请稍后重试')}
            </div>
          )}
          {reconcileMutation.isError && (
            <div
              role="alert"
              className="rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive"
            >
              扫描 Inbox 失败：{getErrorMessage(reconcileMutation.error, '请稍后重试')}
            </div>
          )}
          {reconcileResult && (
            <div className="rounded bg-muted p-2.5 text-xs">
              扫描 {reconcileResult.scanned} 项 · 新入队 {reconcileResult.ingested.length} 项 · 已导入跳过{' '}
              {reconcileResult.skippedAlreadyImported.length} 项 · 未稳定跳过{' '}
              {reconcileResult.skippedUnstable.length} 项
              {reconcileResult.failed.length > 0 && ` · 失败 ${reconcileResult.failed.length} 项`}
            </div>
          )}
        </div>
      </div>

      <div className="rounded-lg border bg-card p-5 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="font-medium">导入任务历史（{pagination?.total ?? sessions.length}）</h2>
          <Button size="sm" variant="ghost" onClick={() => importsQuery.refetch()}>
            <RefreshCw className="mr-1 h-3.5 w-3.5" />
            刷新
          </Button>
        </div>

        {cancelMutation.isError && (
          <div
            role="alert"
            className="rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive"
          >
            取消任务失败：{getErrorMessage(cancelMutation.error, '请稍后重试')}
          </div>
        )}
        {retryMutation.isError && (
          <div
            role="alert"
            className="rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive"
          >
            重试任务失败：{getErrorMessage(retryMutation.error, '请稍后重试')}
          </div>
        )}
        {deleteMutation.isError && (
          <div
            role="alert"
            className="rounded-md border border-destructive/40 bg-destructive/10 p-2.5 text-xs text-destructive"
          >
            删除任务失败：{getErrorMessage(deleteMutation.error, '请稍后重试')}
          </div>
        )}

        {sessions.length === 0 ? (
          <p className="text-sm text-muted-foreground">暂无导入任务，请先创建任务并上传 ZIP/TXT 样本。</p>
        ) : (
          <div className="divide-y">
            {sessions.map((session) => (
              <div
                key={session.id}
                className="flex flex-col gap-3 py-3 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{session.title}</span>
                    <span className="rounded bg-muted px-2 py-0.5 font-mono text-xs">
                      {session.state}
                    </span>
                  </div>
                  <p className="text-xs text-muted-foreground">
                    文件 {session.totalFiles} 个 · 消息 {session.processedMessages} 条 · 重复候选{' '}
                    {session.duplicateCandidates} 条 · 解析器 {session.parserVersion}
                  </p>
                  {session.errorMessage && (
                    <p className="text-xs text-destructive">{session.errorMessage}</p>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {(session.state === 'REVIEW_REQUIRED' || session.state === 'COMMITTED') && (
                    <Button asChild size="sm" variant="outline">
                      <Link to={`/imports/${session.id}/preview`}>
                        {session.state === 'COMMITTED' ? '查看详情' : '预览并归档'}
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
                    <Trash2 className="h-4 w-4 text-destructive" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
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
            <DialogTitle>确认删除导入任务</DialogTitle>
            <DialogDescription>
              确定要删除导入任务「{pendingDeleteSession?.title}」及其暂存记录吗？此操作无法撤销。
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
