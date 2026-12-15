import type { AuthSession } from '@/core/auth/types';
import { AppApiError } from '@/core/http/apiError';
import { http, tokenStore } from '@/services/http';
import { queryClient } from '@/services/queryClient';
import { logout, refreshSession } from './api/authApi';
import { useAuthStore } from './store/authStore';

/** 单调递增会话纪元：防止登出/清空会话后，在途 refreshSession() 决议时复活旧会话。 */
let sessionEpoch = 0;

/** 登录 / 注册成功后写入会话。 */
export function applySession(session: AuthSession) {
  sessionEpoch += 1;
  tokenStore.set(session.accessToken);
  useAuthStore.getState().setUser(session.user);
}

/** 清空会话：Token、用户、所有接口缓存。 */
export function clearSession() {
  sessionEpoch += 1;
  tokenStore.clear();
  useAuthStore.getState().clear();
  queryClient.clear();
}

/** 应用启动时尝试用刷新凭证恢复登录态。 */
export async function restoreSession() {
  const epoch = sessionEpoch;
  try {
    const session = await refreshSession();
    if (epoch !== sessionEpoch) {
      if (useAuthStore.getState().status !== 'authenticated') {
        tokenStore.clear();
      }
      return;
    }
    tokenStore.set(session.accessToken);
    useAuthStore.getState().setUser(session.user);
  } catch {
    if (epoch === sessionEpoch) {
      clearSession();
    }
  }
}

export async function signOut() {
  sessionEpoch += 1;
  try {
    await logout();
  } finally {
    clearSession();
  }
}

/** 把鉴权逻辑注册到 HTTP 客户端：401 自动刷新、刷新失败清空会话。在应用入口调用一次。 */
export function setupAuth() {
  http.setRefreshHandler(async () => {
    const epoch = sessionEpoch;
    const session = await refreshSession();
    if (epoch !== sessionEpoch) {
      if (useAuthStore.getState().status !== 'authenticated') {
        tokenStore.clear();
      }
      throw new AppApiError('Session cleared during token refresh', { status: 401 });
    }
    tokenStore.set(session.accessToken);
    useAuthStore.getState().setUser(session.user);
    return session.accessToken;
  });
  http.setUnauthorizedHandler(() => clearSession());
}
