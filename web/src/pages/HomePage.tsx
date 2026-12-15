import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { AlertTriangle, Archive, FolderInput, ShieldCheck, Wifi } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { getSystemStatus } from '@/features/chatflow/api/chatflowApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';

function formatMiB(bytes: number): string {
  return `${Math.round(bytes / (1024 * 1024))} MiB`;
}

export function HomePage() {
  const { t } = useTranslation();
  useDocumentTitle(t('nav.home'));

  const statusQuery = useQuery({
    queryKey: ['chatflow', 'system-status'],
    queryFn: getSystemStatus,
  });

  const status = statusQuery.data;

  return (
    <div className="space-y-6">
      <section className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight">{t('common.appName')}</h1>
        <p className="text-sm text-muted-foreground">{t('chatflow.subtitle')}</p>
      </section>

      <section className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4">
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" />
          <div className="space-y-1 text-sm">
            <p className="font-medium">{t('chatflow.p0BannerTitle')}</p>
            <p className="text-muted-foreground">{t('chatflow.p0BannerDesc')}</p>
          </div>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-2">
        <div className="rounded-lg border bg-card p-5 space-y-3">
          <div className="flex items-center gap-2 font-medium">
            <Wifi className="h-4 w-4 text-primary" />
            <span>{t('chatflow.receiverCardTitle')}</span>
          </div>
          {statusQuery.isLoading ? (
            <p className="text-sm text-muted-foreground">正在获取接收端状态…</p>
          ) : status ? (
            <dl className="grid grid-cols-2 gap-y-2 text-sm">
              <dt className="text-muted-foreground">接收设备名</dt>
              <dd className="font-mono">{status.receiver.alias}</dd>
              <dt className="text-muted-foreground">LocalSend 端口</dt>
              <dd className="font-mono">TCP/UDP {status.receiver.localsendPort}</dd>
              <dt className="text-muted-foreground">Inbox 目录状态</dt>
              <dd>{status.receiver.inboxReady ? '已就绪（只读扫描）' : '未创建（启动后自动配置）'}</dd>
              <dt className="text-muted-foreground">公网上传端口</dt>
              <dd>{status.receiver.publicUploadEnabled ? '已开启' : '已关闭（仅局域网 MVP）'}</dd>
            </dl>
          ) : (
            <p className="text-sm text-destructive">无法连接后端接口（请确认 Django 服务已在 9000 端口启动）。</p>
          )}
        </div>

        <div className="rounded-lg border bg-card p-5 space-y-3">
          <div className="flex items-center gap-2 font-medium">
            <ShieldCheck className="h-4 w-4 text-emerald-600" />
            <span>{t('chatflow.limitsCardTitle')}</span>
          </div>
          {status ? (
            <dl className="grid grid-cols-2 gap-y-2 text-sm">
              <dt className="text-muted-foreground">单包体积上限</dt>
              <dd className="font-mono">{formatMiB(status.limits.maxZipBytes)}</dd>
              <dt className="text-muted-foreground">累计解压上限</dt>
              <dd className="font-mono">{formatMiB(status.limits.maxUncompressedBytes)}</dd>
              <dt className="text-muted-foreground">最大条目 / 嵌套深度</dt>
              <dd className="font-mono">
                {status.limits.maxEntries} / {status.limits.maxDepth} 层
              </dd>
              <dt className="text-muted-foreground">最大压缩比</dt>
              <dd className="font-mono">{status.limits.maxCompressionRatio}:1</dd>
            </dl>
          ) : (
            <p className="text-sm text-muted-foreground">100 MiB 归档 / 500 MiB 累计解压 / 5000 条目 / 8 层深度 / 100:1 压缩比。</p>
          )}
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="text-base font-medium">{t('chatflow.quickActionsTitle')}</h2>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="flex flex-col justify-between rounded-lg border bg-card p-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2 font-medium">
                <ShieldCheck className="h-4 w-4" />
                <span>{t('chatflow.diagnosticsTitle')}</span>
              </div>
              <p className="text-xs text-muted-foreground">{t('chatflow.diagnosticsDesc')}</p>
            </div>
            <div className="mt-4">
              <Button asChild size="sm" className="w-full">
                <Link to="/diagnostics">打开 P0 诊断</Link>
              </Button>
            </div>
          </div>

          <div className="flex flex-col justify-between rounded-lg border bg-card p-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2 font-medium">
                <FolderInput className="h-4 w-4" />
                <span>{t('chatflow.importsTitle')}</span>
              </div>
              <p className="text-xs text-muted-foreground">{t('chatflow.importsDesc')}</p>
            </div>
            <div className="mt-4">
              <Button asChild size="sm" variant="outline" className="w-full">
                <Link to="/imports">进入接收中心</Link>
              </Button>
            </div>
          </div>

          <div className="flex flex-col justify-between rounded-lg border bg-card p-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2 font-medium">
                <Archive className="h-4 w-4" />
                <span>{t('chatflow.archiveTitle')}</span>
              </div>
              <p className="text-xs text-muted-foreground">{t('chatflow.archiveDesc')}</p>
            </div>
            <div className="mt-4">
              <Button asChild size="sm" variant="outline" className="w-full">
                <Link to="/archive">浏览聊天库</Link>
              </Button>
            </div>
          </div>
        </div>
      </section>

      <section className="rounded-lg border bg-card p-5 space-y-2 text-sm">
        <h2 className="font-medium">局域网 LocalSend 采集指引（P0 真机验证）</h2>
        <ol className="list-decimal space-y-1 pl-5 text-muted-foreground">
          <li>在宿主机安装桌面版 LocalSend，配置接收目录并保持手机与主机在同一局域网（开放 TCP/UDP 53317）。</li>
          <li>在手机微信测试群中多选消息，合并转发到文件传输助手；再尝试二次合并转发并选择 LocalSend。</li>
          <li>传输完成后，在接收中心点击「扫描 Inbox 目录」或直接在「P0 诊断」上传该 ZIP 核对 SHA-256、目录树与编码。</li>
          <li>将诊断 JSON 导出结果记录至仓库的 <code>docs/p0-test-matrix.md</code>，用于输出双端 Go/No-Go 结论。</li>
        </ol>
      </section>
    </div>
  );
}
