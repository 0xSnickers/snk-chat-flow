const CONTROL_CHARS = /[\x00-\x1f\x7f]/;
const AUTH_REDIRECT_PATHS = new Set(['/login', '/register']);

/** 只允许站内相对路径作为登录后的跳转地址，防止开放重定向与登录页循环跳转。 */
export function getSafeRedirect(value: string | null | undefined, fallback = '/'): string {
  if (
    !value ||
    !value.startsWith('/') ||
    value.startsWith('//') ||
    value.includes('\\') ||
    CONTROL_CHARS.test(value)
  ) {
    return fallback;
  }

  try {
    const parsed = new URL(value, 'http://localhost');
    if (parsed.origin !== 'http://localhost') {
      return fallback;
    }

    const normalizedPath = parsed.pathname.replace(/\/+$/, '') || '/';
    if (AUTH_REDIRECT_PATHS.has(normalizedPath)) {
      return fallback;
    }

    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return fallback;
  }
}
