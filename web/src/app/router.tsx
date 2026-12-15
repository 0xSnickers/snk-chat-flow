import { createBrowserRouter } from 'react-router';
import { RouteErrorPage } from '@/components/error/RouteErrorPage';
import { MainLayout } from '@/components/layout/MainLayout';
import { GuestOnly, RequireAuth } from '@/features/auth';
import { NotFoundPage } from '@/pages/NotFoundPage';

export const router = createBrowserRouter([
  {
    element: <MainLayout />,
    errorElement: <RouteErrorPage />,
    children: [
      {
        index: true,
        lazy: async () => ({ Component: (await import('@/pages/HomePage')).HomePage }),
      },
      {
        element: <GuestOnly />,
        children: [
          {
            path: 'login',
            lazy: async () => ({ Component: (await import('@/pages/LoginPage')).LoginPage }),
          },
          {
            path: 'register',
            lazy: async () => ({ Component: (await import('@/pages/RegisterPage')).RegisterPage }),
          },
        ],
      },
      {
        element: <RequireAuth />,
        children: [
          {
            path: 'diagnostics',
            lazy: async () => ({
              Component: (await import('@/pages/DiagnosticsPage')).DiagnosticsPage,
            }),
          },
          {
            path: 'imports',
            lazy: async () => ({ Component: (await import('@/pages/ImportsPage')).ImportsPage }),
          },
          {
            path: 'imports/:importId/preview',
            lazy: async () => ({
              Component: (await import('@/pages/ImportPreviewPage')).ImportPreviewPage,
            }),
          },
          {
            path: 'archive',
            lazy: async () => ({ Component: (await import('@/pages/ArchivePage')).ArchivePage }),
          },
          {
            path: 'analyses',
            lazy: async () => ({ Component: (await import('@/pages/AnalysesPage')).AnalysesPage }),
          },
          {
            path: 'settings',
            lazy: async () => ({ Component: (await import('@/pages/SettingsPage')).SettingsPage }),
          },
          {
            path: 'profile',
            lazy: async () => ({ Component: (await import('@/pages/ProfilePage')).ProfilePage }),
          },
        ],
      },
      { path: '*', Component: NotFoundPage },
    ],
  },
]);
