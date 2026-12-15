import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { Save, Trash2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  getUserSettings,
  purgeAllUserData,
  updateUserSettings,
} from '@/features/chatflow/api/chatflowApi';
import { useDocumentTitle } from '@/hooks/useDocumentTitle';

const COMMON_TIMEZONES = [
  'Asia/Shanghai',
  'Asia/Kuala_Lumpur',
  'Asia/Singapore',
  'Asia/Tokyo',
  'UTC',
  'America/Los_Angeles',
];

export function SettingsPage() {
  const { t } = useTranslation();
  useDocumentTitle(t('nav.settings'));
  const queryClient = useQueryClient();

  const settingsQuery = useQuery({
    queryKey: ['chatflow', 'settings'],
    queryFn: getUserSettings,
  });

  const current = settingsQuery.data;
  const [timezoneName, setTimezoneName] = useState<string | null>(null);
  const [retentionDays, setRetentionDays] = useState<number | null>(null);
  const [defaultMaskPii, setDefaultMaskPii] = useState<boolean | null>(null);
  const [confirmText, setConfirmText] = useState('');
  const [saveMessage, setSaveMessage] = useState('');

  const saveMutation = useMutation({
    mutationFn: () =>
      updateUserSettings({
        timezoneName: timezoneName ?? current?.timezoneName ?? 'Asia/Shanghai',
        retentionDays: retentionDays ?? current?.retentionDays ?? 90,
        defaultMaskPii: defaultMaskPii ?? current?.defaultMaskPii ?? true,
      }),
    onSuccess: () => {
      setSaveMessage('设置已保存。');
      queryClient.invalidateQueries({ queryKey: ['chatflow', 'settings'] });
    },
  });

  const purgeMutation = useMutation({
    mutationFn: () => purgeAllUserData(confirmText),
    onSuccess: () => {
      setConfirmText('');
      queryClient.invalidateQueries({ queryKey: ['chatflow'] });
    },
  });

  const effectiveTz = timezoneName ?? current?.timezoneName ?? 'Asia/Shanghai';
  const effectiveRetention = retentionDays ?? current?.retentionDays ?? 90;
  const effectiveMask = defaultMaskPii ?? current?.defaultMaskPii ?? true;

  return (
    <div className="space-y-6">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">{t('chatflow.settingsTitle')}</h1>
        <p className="text-sm text-muted-foreground">{t('chatflow.settingsDesc')}</p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <div className="rounded-lg border bg-card p-5 space-y-4">
          <h2 className="font-medium">偏好与隐私配置</h2>
          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">日期查询时区</label>
            <select
              value={effectiveTz}
              onChange={(e) => setTimezoneName(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {COMMON_TIMEZONES.map((tz) => (
                <option key={tz} value={tz}>
                  {tz}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1">
            <label className="text-xs text-muted-foreground">原件与归档保留期限（天）</label>
            <Input
              type="number"
              min={1}
              max={3650}
              value={effectiveRetention}
              onChange={(e) => setRetentionDays(Number(e.target.value) || 90)}
            />
          </div>

          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={effectiveMask}
              onChange={(e) => setDefaultMaskPii(e.target.checked)}
            />
            <span>AI 分析默认开启 PII 脱敏</span>
          </label>

          <div className="flex items-center gap-3">
            <Button disabled={saveMutation.isPending} onClick={() => saveMutation.mutate()}>
              <Save className="mr-2 h-4 w-4" />
              {saveMutation.isPending ? '保存中…' : '保存设置'}
            </Button>
            {saveMessage && <span className="text-xs text-emerald-600">{saveMessage}</span>}
          </div>
        </div>

        <div className="rounded-lg border bg-card p-5 space-y-3 text-sm">
          <h2 className="font-medium">服务端运行时状态</h2>
          {current ? (
            <dl className="grid grid-cols-2 gap-y-2">
              <dt className="text-muted-foreground">AI 供应商</dt>
              <dd className="font-mono">{current.ai.provider}</dd>
              <dt className="text-muted-foreground">当前模型</dt>
              <dd className="font-mono">{current.ai.modelName}</dd>
              <dt className="text-muted-foreground">服务端 API Key</dt>
              <dd>{current.ai.cloudKeyConfigured ? '已配置（仅服务端保存）' : '未配置（离线模式）'}</dd>
              <dt className="text-muted-foreground">LocalSend 别名</dt>
              <dd className="font-mono">{current.receiver.alias}</dd>
              <dt className="text-muted-foreground">接收端口</dt>
              <dd className="font-mono">TCP/UDP {current.receiver.localsendPort}</dd>
              <dt className="text-muted-foreground">公网上传</dt>
              <dd>{current.receiver.publicUploadEnabled ? '已开启' : '已禁用（安全默认）'}</dd>
            </dl>
          ) : (
            <p className="text-muted-foreground">正在加载服务端状态…</p>
          )}
        </div>
      </div>

      <div className="rounded-lg border border-destructive/40 bg-destructive/5 p-5 space-y-3">
        <h2 className="font-medium text-destructive">危险操作：清除当前账号全部聊天数据</h2>
        <p className="text-xs text-muted-foreground">
          此操作将永久删除当前账号下的所有导入任务、原件副本、会话、消息与 AI 分析报告（不会删除宿主机
          LocalSend 原始接收目录中的文件）。请输入 <code>DELETE_ALL</code> 确认。
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            className="max-w-xs"
            placeholder="输入 DELETE_ALL 确认"
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
          />
          <Button
            variant="destructive"
            disabled={confirmText !== 'DELETE_ALL' || purgeMutation.isPending}
            onClick={() => purgeMutation.mutate()}
          >
            <Trash2 className="mr-2 h-4 w-4" />
            {purgeMutation.isPending ? '清理中…' : '永久清除数据'}
          </Button>
        </div>
        {purgeMutation.isSuccess && (
          <p className="text-xs text-emerald-600">
            已完成清理（消息 {purgeMutation.data.deletedCounts.messages} 条，原件{' '}
            {purgeMutation.data.deletedCounts.artifacts} 份，报告{' '}
            {purgeMutation.data.deletedCounts.reports} 份）。
          </p>
        )}
      </div>
    </div>
  );
}
