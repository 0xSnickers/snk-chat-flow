import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { useTranslation } from 'react-i18next';
import { Archive, ArrowRight, FolderInput, ShieldCheck, Sparkles, Wifi } from 'lucide-react';
import { getSystemStatus } from '@/features/chatflow/api/chatflowApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';

const QUICK_LINKS = [
  {
    to: '/imports',
    icon: FolderInput,
    titleKey: 'chatflow.importsTitle',
    descKey: 'chatflow.importsDesc',
  },
  {
    to: '/archive',
    icon: Archive,
    titleKey: 'chatflow.archiveTitle',
    descKey: 'chatflow.archiveDesc',
  },
  {
    to: '/analyses',
    icon: Sparkles,
    titleKey: 'chatflow.analysesTitle',
    descKey: 'chatflow.analysesDesc',
  },
  {
    to: '/diagnostics',
    icon: ShieldCheck,
    titleKey: 'chatflow.diagnosticsTitle',
    descKey: 'chatflow.diagnosticsDesc',
  },
] as const;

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
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-xl border bg-card p-5">
        <div className="space-y-1">
          <h1 className="text-xl font-semibold tracking-tight">{t('common.appName')}</h1>
          <p className="text-sm text-muted-foreground">{t('chatflow.subtitle')}</p>
        </div>

        <div className="flex items-center gap-2.5 rounded-lg border bg-background px-3 py-2 text-xs">
          <Wifi className="h-4 w-4 text-primary" />
          {statusQuery.isLoading ? (
            <span className="text-muted-foreground">检测服务状态…</span>
          ) : status ? (
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono font-medium">{status.receiver.alias}</span>
              <span className="text-muted-foreground">:{status.receiver.localsendPort}</span>
              <span
                className={
                  status.receiver.inboxReady
                    ? 'rounded-full bg-primary/10 px-2 py-0.5 font-medium text-primary'
                    : 'rounded-full bg-muted px-2 py-0.5 text-muted-foreground'
                }
              >
                {status.receiver.inboxReady ? 'Inbox 已就绪' : 'Inbox 未创建'}
              </span>
            </div>
          ) : (
            <span className="text-destructive">后端未连接</span>
          )}
        </div>
      </section>

      <section className="grid gap-4 sm:grid-cols-2">
        {QUICK_LINKS.map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.to}
              to={item.to}
              className="group flex items-center justify-between rounded-xl border bg-card p-5 transition-colors hover:border-primary/40 hover:bg-accent/30"
            >
              <div className="flex items-start gap-3.5">
                <div className="rounded-lg bg-muted p-2.5 text-foreground">
                  <Icon className="h-5 w-5" />
                </div>
                <div className="space-y-1">
                  <h2 className="font-medium">{t(item.titleKey)}</h2>
                  <p className="text-xs text-muted-foreground">{t(item.descKey)}</p>
                </div>
              </div>
              <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-foreground" />
            </Link>
          );
        })}
      </section>
    </div>
  );
}
