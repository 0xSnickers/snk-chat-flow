import { env } from '@/config/env';
import { normalizeBlobApiError } from '@/core/http/apiError';
import { http, tokenStore } from '@/services/http';
import type {
  AnalysisReport,
  AnalysisScopePreview,
  AnalysisTemplateType,
  CommitResult,
  Conversation,
  DiagnosticReport,
  ImportFileItem,
  ImportPreview,
  ImportSession,
  PageResult,
  ParsedMessage,
  ReconcileReport,
  SystemStatus,
  UserSettings,
} from '../types';

export interface ImportStreamEvent {
  id: string | null;
  event: string;
  data: unknown;
}

export const getSystemStatus = () => http.get<SystemStatus>('/chatflow/system/status');

export const inspectDiagnosticFile = (file: File) => {
  const form = new FormData();
  form.append('file', file);
  return http.post<DiagnosticReport>('/chatflow/diagnostics/inspect', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120_000,
  });
};

export async function downloadSyntheticSampleZip() {
  try {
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
  } catch (error) {
    throw await normalizeBlobApiError(error);
  }
}

export const listImports = (page = 1, limit = 20) =>
  http.get<PageResult<ImportSession>>('/chatflow/imports', { params: { page, limit } });

export const getImportSession = (importId: string) =>
  http.get<ImportSession>(`/chatflow/imports/${importId}`);

export const createImportSession = (title: string) =>
  http.post<ImportSession>('/chatflow/imports', { title });

export const uploadImportFiles = (importId: string, files: File[]) => {
  const form = new FormData();
  for (const file of files) {
    form.append('files', file);
  }
  return http.post<{ session: ImportSession; uploaded: ImportFileItem[] }>(
    `/chatflow/imports/${importId}/files`,
    form,
    {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 120_000,
    },
  );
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
  http.post<ReconcileReport>('/chatflow/inbox/reconcile', importId ? { importId } : {}, {
    timeout: 120_000,
  });

/**
 * 通过 fetch + Authorization Header 订阅导入状态 SSE 流（禁止把 JWT 放进 URL 查询参数）。
 * 返回取消订阅函数，通过 AbortController 清理连接和重连定时器。
 */
export function subscribeImportEvents(
  onEvent: (event: ImportStreamEvent) => void,
  options: { reconnectDelayMs?: number } = {},
): () => void {
  const reconnectDelayMs = options.reconnectDelayMs ?? 5_000;
  const controller = new AbortController();
  let lastEventId: string | null = null;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  let disposed = false;

  const scheduleReconnect = () => {
    if (disposed || controller.signal.aborted) return;
    reconnectTimer = setTimeout(() => {
      void connect();
    }, reconnectDelayMs);
  };

  const emitBlock = (rawBlock: string) => {
    const lines = rawBlock.split(/\r?\n/);
    let id: string | null = null;
    let eventName = 'message';
    const dataLines: string[] = [];

    for (const line of lines) {
      if (!line || line.startsWith(':')) continue;
      if (line.startsWith('id:')) {
        id = line.slice(3).trim();
      } else if (line.startsWith('event:')) {
        eventName = line.slice(6).trim() || 'message';
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart());
      }
    }

    if (id !== null) {
      lastEventId = id;
    }

    if (dataLines.length === 0) return;

    const rawData = dataLines.join('\n');
    let parsed: unknown = rawData;
    try {
      parsed = JSON.parse(rawData);
    } catch {
      // 保留原始文本
    }

    onEvent({ id, event: eventName, data: parsed });
  };

  const connect = async () => {
    if (disposed || controller.signal.aborted) return;

    const token = tokenStore.get();
    if (!token) {
      scheduleReconnect();
      return;
    }

    const baseUrl = env.apiBaseUrl.replace(/\/+$/, '');
    const query = lastEventId ? `?lastEventId=${encodeURIComponent(lastEventId)}` : '';
    const url = `${baseUrl}/chatflow/events${query}`;

    const headers: Record<string, string> = {
      Accept: 'text/event-stream',
      Authorization: `Bearer ${token}`,
    };
    if (lastEventId) {
      headers['Last-Event-ID'] = lastEventId;
    }

    try {
      const response = await fetch(url, {
        method: 'GET',
        headers,
        credentials: 'include',
        signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        scheduleReconnect();
        return;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (!disposed && !controller.signal.aborted) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const blocks = buffer.split(/\r?\n\r?\n/);
        buffer = blocks.pop() ?? '';
        for (const block of blocks) {
          emitBlock(block);
        }
      }

      if (buffer.trim()) {
        emitBlock(buffer);
      }
    } catch (error) {
      if (controller.signal.aborted || (error instanceof Error && error.name === 'AbortError')) {
        return;
      }
    }

    scheduleReconnect();
  };

  void connect();

  return () => {
    disposed = true;
    if (reconnectTimer !== null) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    controller.abort();
  };
}

export const listConversations = () => http.get<Conversation[]>('/chatflow/conversations');

export const listMessages = (params: {
  conversationId?: string;
  query?: string;
  from?: string;
  to?: string;
  page?: number;
  limit?: number;
}) =>
  http.get<PageResult<ParsedMessage>>('/chatflow/messages', {
    params: {
      ...(params.conversationId ? { conversationId: params.conversationId } : {}),
      ...(params.query ? { query: params.query } : {}),
      ...(params.from ? { from: params.from } : {}),
      ...(params.to ? { to: params.to } : {}),
      ...(params.page !== undefined ? { page: params.page } : {}),
      ...(params.limit !== undefined ? { limit: params.limit } : {}),
    },
  });

export async function downloadArchiveExport(
  exportFormat: 'json' | 'markdown' | 'txt',
  params: { conversationId?: string; query?: string; from?: string; to?: string } = {},
) {
  try {
    const response = await http.instance.get<Blob>('/chatflow/messages/export', {
      params: {
        exportFormat,
        ...(params.conversationId ? { conversationId: params.conversationId } : {}),
        ...(params.query ? { query: params.query } : {}),
        ...(params.from ? { from: params.from } : {}),
        ...(params.to ? { to: params.to } : {}),
      },
      responseType: 'blob',
      timeout: 120_000,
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
  } catch (error) {
    throw await normalizeBlobApiError(error);
  }
}

// ---- P2 AI Analysis ----

export const previewAnalysisScope = (payload: {
  conversationId?: string;
  dateFrom?: string;
  dateTo?: string;
  maskPii: boolean;
}) =>
  http.post<AnalysisScopePreview>('/chatflow/analyses/preview-scope', {
    ...payload,
    dateFrom: payload.dateFrom || undefined,
    dateTo: payload.dateTo || undefined,
  });

export const listAnalyses = () => http.get<AnalysisReport[]>('/chatflow/analyses');

export const getAnalysis = (analysisId: string) =>
  http.get<AnalysisReport>(`/chatflow/analyses/${analysisId}`);

export const createAnalysis = (payload: {
  conversationId?: string;
  dateFrom?: string;
  dateTo?: string;
  templateType: AnalysisTemplateType;
  customPrompt?: string;
  maskPii: boolean;
  consentConfirmed: boolean;
  title?: string;
}) =>
  http.post<AnalysisReport>(
    '/chatflow/analyses',
    {
      ...payload,
      dateFrom: payload.dateFrom || undefined,
      dateTo: payload.dateTo || undefined,
    },
    {
      timeout: 60_000,
    },
  );

export const retryAnalysis = (analysisId: string) =>
  http.post<AnalysisReport>(`/chatflow/analyses/${analysisId}/retry`, undefined, {
    timeout: 60_000,
  });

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
