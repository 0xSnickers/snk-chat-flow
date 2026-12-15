import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { DiagnosticsSummary } from './DiagnosticsSummary';
import type { DiagnosticReport } from '../types';

const mockReport: DiagnosticReport = {
  inspection: {
    filename: 'synthetic-wechat.zip',
    sizeBytes: 2048,
    sha256: 'a'.repeat(64),
    mimeType: 'application/zip',
    detectedKind: 'zip',
    encoding: null,
    safe: true,
    checks: [
      { name: 'max_file_size', passed: true, detail: '2048 / 104857600 bytes' },
      { name: 'path_traversal_and_symlinks', passed: true, detail: 'Clean' },
    ],
    warnings: [],
    totalEntries: 1,
    totalUncompressedBytes: 512,
    maxDepthSeen: 1,
    entries: [
      {
        path: 'chat.txt',
        depth: 1,
        isDir: false,
        compressedBytes: 256,
        uncompressedBytes: 512,
        crc32: 'deadbeef',
        isNestedZip: false,
        encoding: 'utf-8-sig',
        contentPreview: 'Alice: hello',
      },
    ],
    entriesTruncated: false,
  },
  parser: {
    adapter: 'synthetic-generic-v1',
    isSyntheticAdapter: true,
    note: 'Synthetic adapter active.',
  },
  warnings: [],
  parsedCount: 1,
  sampleMessages: [
    {
      artifactId: 'art-1',
      conversationTitle: '产品研发测试群',
      senderName: 'Alice',
      senderExternalId: null,
      timestamp: '2026-12-15T00:02:05+00:00',
      rawTime: '2026-12-15 00:02:05',
      timePrecision: 'second',
      type: 'text',
      content: '跨午夜测试',
      sourceMessageId: null,
      parentNodeId: null,
      sourcePath: 'chat.txt',
      sourceOrdinal: 1,
      attachmentIds: [],
      warnings: [],
    },
  ],
  p0Notice: 'Synthetic diagnostic only.',
};

describe('DiagnosticsSummary', () => {
  it('renders inspection metadata, SHA-256, archive entries, and parsed preview', () => {
    render(<DiagnosticsSummary report={mockReport} />);
    expect(screen.getByText('synthetic-wechat.zip')).toBeInTheDocument();
    expect(screen.getByText('a'.repeat(64))).toBeInTheDocument();
    expect(screen.getByText('chat.txt')).toBeInTheDocument();
    expect(screen.getByText('跨午夜测试')).toBeInTheDocument();
  });

  it('renders failed inspection checks with a failure icon and destructive status', () => {
    const failedReport: DiagnosticReport = {
      ...mockReport,
      inspection: {
        ...mockReport.inspection,
        safe: false,
        checks: [
          { name: 'max_file_size', passed: true, detail: '2048 / 104857600 bytes' },
          { name: 'zip_bomb_ratio', passed: false, detail: 'Compression ratio 250:1 exceeds 100:1' },
        ],
      },
    };

    render(<DiagnosticsSummary report={failedReport} />);

    const failedIcon = screen.getByLabelText('failed');
    expect(failedIcon).toBeInTheDocument();
    expect(failedIcon.closest('li')).toHaveAttribute('data-check-status', 'failed');
    expect(screen.getByText('Compression ratio 250:1 exceeds 100:1')).toHaveClass(
      'text-destructive',
    );
  });
});
