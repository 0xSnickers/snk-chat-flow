import { useState, type ChangeEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Download, FileArchive, Upload } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getErrorMessage } from '@/core/http/apiError';
import {
  downloadSyntheticSampleZip,
  inspectDiagnosticFile,
} from '@/features/chatflow/api/chatflowApi';
import { DiagnosticsSummary } from '@/features/chatflow/components/DiagnosticsSummary';
import type { DiagnosticReport } from '@/features/chatflow/types';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';

export function DiagnosticsPage() {
  const { t } = useTranslation();
  useDocumentTitle(t('nav.diagnostics'));

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [report, setReport] = useState<DiagnosticReport | null>(null);

  const inspectMutation = useMutation({
    mutationFn: (file: File) => inspectDiagnosticFile(file),
    onSuccess: (data) => setReport(data),
  });

  const downloadSampleMutation = useMutation({
    mutationFn: downloadSyntheticSampleZip,
  });

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null;
    setSelectedFile(file);
    setReport(null);
    inspectMutation.reset();
  };

  const handleDownloadJson = () => {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], {
      type: 'application/json;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `p0-diagnostic-${report.inspection.sha256.slice(0, 12)}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-2xl font-semibold tracking-tight">{t('chatflow.diagnosticsTitle')}</h1>
          <p className="text-sm text-muted-foreground">{t('chatflow.diagnosticsDesc')}</p>
        </div>
        <Button
          variant="outline"
          size="sm"
          disabled={downloadSampleMutation.isPending}
          onClick={() => downloadSampleMutation.mutate()}
        >
          <FileArchive className="mr-2 h-4 w-4" />
          {downloadSampleMutation.isPending ? '下载中…' : '下载合成测试 ZIP'}
        </Button>
      </div>

      {downloadSampleMutation.isError && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
        >
          下载合成测试 ZIP 失败：{getErrorMessage(downloadSampleMutation.error, '请稍后重试')}
        </div>
      )}

      <div className="rounded-lg border bg-card p-5 space-y-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <input
            type="file"
            accept=".zip,.txt,.json,.md"
            onChange={handleFileChange}
            className="block w-full text-sm file:mr-3 file:rounded-md file:border file:border-input file:bg-background file:px-3 file:py-1.5 file:text-sm file:font-medium hover:file:bg-accent"
          />
          <div className="flex shrink-0 gap-2">
            <Button
              disabled={!selectedFile || inspectMutation.isPending}
              onClick={() => selectedFile && inspectMutation.mutate(selectedFile)}
            >
              <Upload className="mr-2 h-4 w-4" />
              {inspectMutation.isPending ? '检测中…' : '开始安全诊断'}
            </Button>
            {report && (
              <Button variant="outline" onClick={handleDownloadJson}>
                <Download className="mr-2 h-4 w-4" />
                导出诊断 JSON
              </Button>
            )}
          </div>
        </div>

        {inspectMutation.isError && (
          <div
            role="alert"
            className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
          >
            校验未通过：{getErrorMessage(inspectMutation.error, '请稍后重试')}
          </div>
        )}
      </div>

      {report && <DiagnosticsSummary report={report} />}
    </div>
  );
}
