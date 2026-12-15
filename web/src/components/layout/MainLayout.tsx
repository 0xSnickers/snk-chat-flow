import { Link, NavLink, Outlet } from 'react-router';
import { cn } from '@/core/utils/cn';
import { useTranslation } from 'react-i18next';
import { AppControls } from './AppControls';
import { RouteTracker } from './RouteTracker';

const navItems = [
  { to: '/', labelKey: 'nav.home', end: true },
  { to: '/imports', labelKey: 'nav.imports', end: false },
  { to: '/archive', labelKey: 'nav.archive', end: false },
  { to: '/analyses', labelKey: 'nav.analyses', end: false },
  { to: '/diagnostics', labelKey: 'nav.diagnostics', end: false },
  { to: '/settings', labelKey: 'nav.settings', end: false },
] as const;

export function MainLayout() {
  const { t } = useTranslation();

  return (
    <div className="min-h-screen bg-background text-foreground">
      <RouteTracker />
      <header className="sticky top-0 z-20 border-b bg-background/95 backdrop-blur">
        <div className="mx-auto flex min-h-14 max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-2">
          <nav className="flex flex-wrap items-center gap-1 text-sm">
            <Link to="/" className="mr-3 font-semibold tracking-tight">
              {t('common.appName')}
            </Link>
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cn(
                    'rounded-md px-2.5 py-1.5 text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground',
                    isActive && 'bg-accent font-medium text-foreground',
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
      <main className="mx-auto max-w-5xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
