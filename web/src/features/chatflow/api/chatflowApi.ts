import { http } from '@/services/http';
import type {
  AnalysisReport,
  AnalysisScopePreview,
  AnalysisTemplateType,
  CommitResult,
  Conversation,
  DiagnosticReport,
  ImportPreview,
  ImportSession,
  PageResult,
  ParsedMessage,
  ReconcileReport,
  SystemStatus,
  UserSettings,
} from '../types';

export const getSystemStatus = () => http.get<SystemStatus>('/chatflow/system/status');

export const inspectDiagnosticFile = (file: File) => {
  const form = new FormData();
  form.append('file', file);
  return http.post<DiagnosticReport>('/chatflow/diagnostics/inspect', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
};

export async function downloadSyntheticSampleZip() {
  const response = await http.instance.get<Blob>('/chatflow/diagnostics/synthetic-sample', {
    responseType: 'blob',
  });
  const url = URL.createObjectURL(response.data);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'chatflow-synthetic-sample.zip';
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export const listImports = (page = 1, limit = 20) =>
  http.get<PageResult<ImportSession>>('/chatflow/imports', { params: { page, limit } });

export const createImportSession = (title: string) =>
  http.post<ImportSession>('/chatflow/imports', { title });

export const uploadImportFiles = (importId: string, files: File[]) => {
  const form = new FormData();
  for (const file of files) {
    form.append('files', file);
  }
  return http.post<{ session: ImportSession }>(`/chatflow/imports/${importId}/files`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
};

export const getImportPreview = (importId: string, page = 1, limit = 50) =>
  http.get<ImportPreview>(`/chatflow/imports/${importId}/preview`, { params: { page, limit } });

export const commitImport = (
  importId: string,
  payload: { conversationTitle?: string; conversationId?: string; skipDuplicates?: boolean },
) => http.post<CommitResult>(`/chatflow/imports/${importId}/commit`, payload);

export const cancelImport = (importId: string) =>
  http.post<ImportSession>(`/chatflow/imports/${importId}/cancel`);

export const retryImport = (importId: string) =>
  http.post<ImportSession>(`/chatflow/imports/${importId}/retry`);

export const deleteImport = (importId: string) =>
  http.delete<{ deleted: boolean; id: string }>(`/chatflow/imports/${importId}`);

export const triggerInboxReconcile = (importId?: string) =>
  http.post<ReconcileReport>('/chatflow/inbox/reconcile', importId ? { importId } : {});

export const listConversations = () => http.get<Conversation[]>('/chatflow/conversations');

export const listMessages = (params: {
  conversationId?: string;
  query?: string;
  page?: number;
  limit?: number;
}) => http.get<PageResult<ParsedMessage>>('/chatflow/messages', { params });

export async function downloadArchiveExport(
  exportFormat: 'json' | 'markdown' | 'txt',
  params: { conversationId?: string; query?: string } = {},
) {
  const response = await http.instance.get<Blob>('/chatflow/messages/export', {
    params: {
      exportFormat,
      ...(params.conversationId ? { conversationId: params.conversationId } : {}),
      ...(params.query ? { query: params.query } : {}),
    },
    responseType: 'blob',
  });
  const ext = exportFormat === 'markdown' ? 'md' : exportFormat;
  const url = URL.createObjectURL(response.data);
  const link = document.createElement('a');
  link.href = url;
  link.download = `chatflow-export.${ext}`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

// ---- P2 AI Analysis ----

export const previewAnalysisScope = (payload: {
  conversationId?: string;
  maskPii: boolean;
}) => http.post<AnalysisScopePreview>('/chatflow/analyses/preview-scope', payload);

export const listAnalyses = () => http.get<AnalysisReport[]>('/chatflow/analyses');

export const getAnalysis = (analysisId: string) =>
  http.get<AnalysisReport>(`/chatflow/analyses/${analysisId}`);

export const createAnalysis = (payload: {
  conversationId?: string;
  templateType: AnalysisTemplateType;
  customPrompt?: string;
  maskPii: boolean;
  consentConfirmed: boolean;
  title?: string;
}) => http.post<AnalysisReport>('/chatflow/analyses', payload);

export const deleteAnalysis = (analysisId: string) =>
  http.delete<{ deleted: boolean; id: string }>(`/chatflow/analyses/${analysisId}`);

// ---- Settings & Data Governance ----

export const getUserSettings = () => http.get<UserSettings>('/chatflow/settings');

export const updateUserSettings = (payload: {
  timezoneName?: string;
  retentionDays?: number;
  defaultMaskPii?: boolean;
}) => http.patch<UserSettings>('/chatflow/settings', payload);

export const purgeAllUserData = (confirmText: string) =>
  http.post<{ purged: boolean; deletedCounts: Record<string, number> }>(
    '/chatflow/settings/purge-all',
    { confirmText },
  );
