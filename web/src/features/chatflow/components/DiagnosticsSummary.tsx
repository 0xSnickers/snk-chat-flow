import { AlertTriangle, CheckCircle2, FileArchive, ShieldCheck, XCircle } from 'lucide-react';
import type { DiagnosticReport } from '../types';

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}

export function DiagnosticsSummary({ report }: { report: DiagnosticReport }) {
  const { inspection, parser, warnings, parsedCount, sampleMessages, p0Notice } = report;

  return (
    <div className="space-y-6">
      <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 text-sm">
        <div className="flex items-start gap-2">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div>
            <p className="font-medium text-foreground">{parser.adapter || 'synthetic-generic-v1'}</p>
            <p className="mt-1 text-muted-foreground">{p0Notice}</p>
          </div>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border bg-card p-4">
          <p className="text-xs text-muted-foreground">文件名 / 类型</p>
          <p className="mt-1 truncate font-medium" title={inspection.filename}>
            {inspection.filename}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            {inspection.detectedKind.toUpperCase()} · {inspection.mimeType}
          </p>
        </div>
        <div className="rounded-lg border bg-card p-4">
          <p className="text-xs text-muted-foreground">大小 / 累计解压</p>
          <p className="mt-1 font-medium">{formatBytes(inspection.sizeBytes)}</p>
          <p className="mt-1 text-xs text-muted-foreground">
            解压总计：{formatBytes(inspection.totalUncompressedBytes)}
          </p>
        </div>
        <div className="rounded-lg border bg-card p-4">
          <p className="text-xs text-muted-foreground">条目数 / 嵌套深度</p>
          <p className="mt-1 font-medium">
            {inspection.totalEntries} 项 / 深度 {inspection.maxDepthSeen}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">
            编码：{inspection.encoding ?? '见子文件'}
          </p>
        </div>
        <div className="rounded-lg border bg-card p-4">
          <p className="text-xs text-muted-foreground">合成解析消息数</p>
          <p className="mt-1 font-medium">{parsedCount}</p>
          <p className="mt-1 text-xs text-muted-foreground">
            告警：{warnings.length + inspection.warnings.length} 条
          </p>
        </div>
      </div>

      <div className="rounded-lg border bg-card p-4">
        <p className="text-xs text-muted-foreground">SHA-256</p>
        <code className="mt-1 block break-all rounded bg-muted px-2.5 py-1.5 text-xs">
          {inspection.sha256}
        </code>
      </div>

      <div className="rounded-lg border bg-card p-4">
        <div className="mb-3 flex items-center gap-2 font-medium">
          <ShieldCheck className="h-4 w-4 text-emerald-600" />
          <span>安全与完整性校验</span>
        </div>
        <ul className="space-y-2 text-sm">
          {inspection.checks.map((check) => (
            <li
              key={check.name}
              data-check-status={check.passed ? 'passed' : 'failed'}
              className="flex items-start gap-2"
            >
              {check.passed ? (
                <CheckCircle2
                  aria-label="passed"
                  className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600"
                />
              ) : (
                <XCircle
                  aria-label="failed"
                  className="mt-0.5 h-4 w-4 shrink-0 text-destructive"
                />
              )}
              <div>
                <span className="font-mono text-xs font-medium">{check.name}</span>
                <span
                  className={`ml-2 ${check.passed ? 'text-muted-foreground' : 'text-destructive'}`}
                >
                  {check.detail}
                </span>
              </div>
            </li>
          ))}
        </ul>
      </div>

      <div className="rounded-lg border bg-card p-4">
        <div className="mb-3 flex items-center gap-2 font-medium">
          <FileArchive className="h-4 w-4" />
          <span>归档目录树（{inspection.entries.length}）</span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b text-muted-foreground">
                <th className="py-2 pr-4">路径</th>
                <th className="py-2 pr-4">深度</th>
                <th className="py-2 pr-4">压缩 / 原始</th>
                <th className="py-2 pr-4">编码</th>
                <th className="py-2">CRC32</th>
              </tr>
            </thead>
            <tbody>
              {inspection.entries.map((entry) => (
                <tr key={entry.path} className="border-b last:border-0">
                  <td className="py-2 pr-4 font-mono">
                    {entry.path}
                    {entry.isNestedZip ? ' [NESTED ZIP]' : ''}
                  </td>
                  <td className="py-2 pr-4">{entry.depth}</td>
                  <td className="py-2 pr-4">
                    {formatBytes(entry.compressedBytes)} / {formatBytes(entry.uncompressedBytes)}
                  </td>
                  <td className="py-2 pr-4">{entry.encoding ?? '-'}</td>
                  <td className="py-2 font-mono">{entry.crc32}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {sampleMessages.length > 0 && (
        <div className="rounded-lg border bg-card p-4">
          <p className="mb-3 font-medium">合成解析预览（前 {sampleMessages.length} 条）</p>
          <div className="space-y-2">
            {sampleMessages.map((msg) => (
              <div
                key={`${msg.artifactId ?? ''}-${msg.sourcePath}-${msg.sourceOrdinal}`}
                className="rounded border bg-background p-3 text-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                  <span className="font-medium text-foreground">
                    {msg.senderName ?? '未知发送人'}
                    {msg.conversationTitle ? ` · ${msg.conversationTitle}` : ''}
                  </span>
                  <span>
                    {msg.rawTime ?? '未知时间'} ({msg.timePrecision}) · #{msg.sourceOrdinal}
                  </span>
                </div>
                <p className="mt-1 whitespace-pre-wrap">{msg.content}</p>
                {msg.warnings.length > 0 && (
                  <p className="mt-1 text-xs text-amber-600">
                    Warnings: {msg.warnings.join(', ')}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
