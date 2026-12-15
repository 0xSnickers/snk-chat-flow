import { Link, NavLink, Outlet } from 'react-router';
import { cn } from '@/core/utils/cn';
import { useTranslation } from 'react-i18next';
import { AppControls } from './AppControls';
import { RouteTracker } from './RouteTracker';

const navItems = [
  { to: '/', labelKey: 'nav.home', end: true },
  { to: '/diagnostics', labelKey: 'nav.diagnostics', end: false },
  { to: '/imports', labelKey: 'nav.imports', end: false },
  { to: '/archive', labelKey: 'nav.archive', end: false },
  { to: '/analyses', labelKey: 'nav.analyses', end: false },
  { to: '/settings', labelKey: 'nav.settings', end: false },
  { to: '/profile', labelKey: 'nav.profile', end: false },
] as const;

export function MainLayout() {
  const { t } = useTranslation();

  return (
    <div className="min-h-screen bg-background text-foreground">
      <RouteTracker />
      <header className="border-b bg-background/95 backdrop-blur">
        <div className="mx-auto flex min-h-14 max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-2">
          <nav className="flex flex-wrap items-center gap-4 text-sm">
            <Link to="/" className="font-semibold tracking-tight">
              {t('common.appName')}
            </Link>
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cn(
                    'text-muted-foreground transition-colors hover:text-foreground',
                    isActive && 'font-medium text-foreground',
                  )
                }
              >
                {t(item.labelKey)}
              </NavLink>
            ))}
          </nav>
          <AppControls />
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
