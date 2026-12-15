import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { AnalysisReport } from '@/features/chatflow/types';
import { AnalysesPage, getSafeExternalUrl } from './AnalysesPage';

const mocks = vi.hoisted(() => ({
  getUserSettings: vi.fn(),
  listConversations: vi.fn(),
  listAnalyses: vi.fn(),
  getAnalysis: vi.fn(),
  retryAnalysis: vi.fn(),
  deleteAnalysis: vi.fn(),
  previewAnalysisScope: vi.fn(),
  createAnalysis: vi.fn(),
}));

vi.mock('react-i18next', () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

vi.mock('@/hooks/useDocumentTitle', () => ({
  useDocumentTitle: () => undefined,
}));

vi.mock('@/features/chatflow/api/chatflowApi', () => ({
  getUserSettings: mocks.getUserSettings,
  listConversations: mocks.listConversations,
  listAnalyses: mocks.listAnalyses,
  getAnalysis: mocks.getAnalysis,
  retryAnalysis: mocks.retryAnalysis,
  deleteAnalysis: mocks.deleteAnalysis,
  previewAnalysisScope: mocks.previewAnalysisScope,
  createAnalysis: mocks.createAnalysis,
}));

function renderAnalysesPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AnalysesPage />
    </QueryClientProvider>,
  );
}

describe('getSafeExternalUrl', () => {
  it('allows only http and https URLs and rejects javascript/data/invalid URLs', () => {
    expect(getSafeExternalUrl('https://example.com/docs?a=1')).toBe('https://example.com/docs?a=1');
    expect(getSafeExternalUrl('http://localhost:8080/test')).toBe('http://localhost:8080/test');
    expect(getSafeExternalUrl('javascript:alert(1)')).toBeNull();
    expect(getSafeExternalUrl('JAVASCRIPT:alert(1)')).toBeNull();
    expect(getSafeExternalUrl('data:text/html,<script>alert(1)</script>')).toBeNull();
    expect(getSafeExternalUrl('not-a-valid-url')).toBeNull();
  });
});

describe('AnalysesPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getUserSettings.mockResolvedValue({
      timezoneName: 'Asia/Shanghai',
      retentionDays: 90,
      defaultMaskPii: true,
      updatedAt: '2026-12-15T00:00:00Z',
      ai: { provider: 'mock', modelName: 'mock-v1', cloudKeyConfigured: false },
      receiver: {
        alias: 'ChatFlow',
        localsendPort: 53317,
        inboxReady: true,
        publicUploadEnabled: false,
      },
    });
    mocks.listConversations.mockResolvedValue([]);
  });

  it('renders a FAILED report with empty result without crashing and wires retry button', async () => {
    const failedReport: AnalysisReport = {
      id: 'rep-failed-1',
      title: '失败的群聊日报',
      conversationId: null,
      conversationTitle: null,
      templateType: 'daily_brief',
      customPrompt: '',
      dateFrom: null,
      dateTo: null,
      maskPii: true,
      consentConfirmed: true,
      authorizedAt: '2026-12-15T01:00:00Z',
      provider: 'openai',
      modelName: 'gpt-4o-mini',
      status: 'FAILED',
      messageCount: 12,
      result: {},
      usage: {},
      errorMessage: 'Upstream provider timeout',
      createdAt: '2026-12-15T01:00:00Z',
      updatedAt: '2026-12-15T01:00:10Z',
    };

    mocks.listAnalyses.mockResolvedValue([failedReport]);
    mocks.getAnalysis.mockResolvedValue(failedReport);
    mocks.retryAnalysis.mockResolvedValue({
      ...failedReport,
      status: 'COMPLETED',
      errorMessage: '',
      result: {
        summary: '重试成功摘要',
        highlights: [],
        todos: [],
        resources: [],
        warnings: [],
      },
    });

    renderAnalysesPage();

    const reportButton = await screen.findByText('失败的群聊日报');
    fireEvent.click(reportButton);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Upstream provider timeout');

    const retryBtn = screen.getByRole('button', { name: /重试分析/ });
    fireEvent.click(retryBtn);

    await waitFor(() => {
      expect(mocks.retryAnalysis).toHaveBeenCalledWith('rep-failed-1');
    });
    expect(await screen.findByText('重试成功摘要')).toBeInTheDocument();
  });

  it('sanitizes javascript: resource URLs as plain text while rendering https links safely', async () => {
    const reportWithResources: AnalysisReport = {
      id: 'rep-xss-1',
      title: '资源链接安全测试',
      conversationId: null,
      conversationTitle: null,
      templateType: 'resources',
      customPrompt: '',
      dateFrom: null,
      dateTo: null,
      maskPii: true,
      consentConfirmed: true,
      authorizedAt: '2026-12-15T01:00:00Z',
      provider: 'mock',
      modelName: 'mock-v1',
      status: 'COMPLETED',
      messageCount: 5,
      result: {
        summary: '包含危险和正常链接',
        highlights: [],
        todos: [],
        resources: [
          {
            url: 'javascript:alert(document.cookie)',
            description: 'Malicious payload',
            messageIds: [],
          },
          {
            url: 'https://example.com/safe-doc',
            description: 'Safe documentation',
            messageIds: [],
          },
        ],
        warnings: [],
      },
      usage: {},
      errorMessage: '',
      createdAt: '2026-12-15T01:00:00Z',
      updatedAt: '2026-12-15T01:00:10Z',
    };

    mocks.listAnalyses.mockResolvedValue([reportWithResources]);
    mocks.getAnalysis.mockResolvedValue(reportWithResources);

    renderAnalysesPage();

    fireEvent.click(await screen.findByText('资源链接安全测试'));

    const maliciousNode = await screen.findByText('javascript:alert(document.cookie)');
    expect(maliciousNode.tagName).toBe('SPAN');
    expect(maliciousNode.closest('a')).toBeNull();

    const safeLink = screen.getByRole('link', { name: 'https://example.com/safe-doc' });
    expect(safeLink).toHaveAttribute('href', 'https://example.com/safe-doc');
    expect(safeLink).toHaveAttribute('target', '_blank');
    expect(safeLink).toHaveAttribute('rel', 'noopener noreferrer');
  });
});
