import { useEffect } from 'react';
import { useLocation } from 'react-router';
import { telemetry } from '@/services/telemetry';

/** 路由变化时上报页面访问（仅上报 pathname，避免泄露查询参数中的敏感信息）。 */
export function RouteTracker() {
  const { pathname } = useLocation();

  useEffect(() => {
    telemetry.pageView(pathname);
  }, [pathname]);

  return null;
}
