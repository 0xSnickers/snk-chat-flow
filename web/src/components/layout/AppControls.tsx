import { useState } from 'react';
import { Languages, LogOut, Monitor, Moon, Palette, Sun } from 'lucide-react';
import { useNavigate } from 'react-router';
import { useTranslation } from 'react-i18next';
import { localeLabels, locales } from '@/core/i18n/locales';
import { colorModes, themeNames } from '@/core/theme/theme';
import { getNextValue } from '@/core/utils/cycle';
import { Button } from '@/components/ui/button';
import { signOut } from '@/features/auth/session';
import { useAuthStore } from '@/features/auth/store/authStore';
import { useAppPreferences } from '@/providers/appPreferencesContext';

const colorModeIcons = { light: Sun, dark: Moon, system: Monitor } as const;

/** 语言 / 主题色 / 深浅色切换与退出登录。 */
export function AppControls() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { locale, theme, colorMode, changeLocale, changeTheme, changeColorMode } =
    useAppPreferences();
  const isAuthenticated = useAuthStore((state) => state.status === 'authenticated');
  const [signingOut, setSigningOut] = useState(false);
  const ModeIcon = colorModeIcons[colorMode];

  const handleLogout = async () => {
    if (signingOut) return;
    setSigningOut(true);
    try {
      await signOut();
      navigate('/login', { replace: true });
    } finally {
      setSigningOut(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button
        type="button"
        variant="outline"
        size="sm"
        aria-label={t('settings.language')}
        onClick={() => changeLocale(getNextValue(locales, locale))}
      >
        <Languages />
        {localeLabels[locale]}
      </Button>
      <Button
        type="button"
        variant="outline"
        size="sm"
        aria-label={t('settings.theme')}
        onClick={() => changeTheme(getNextValue(themeNames, theme))}
      >
        <Palette className="text-primary" />
        {t(`settings.themeNames.${theme}`)}
      </Button>
      <Button
        type="button"
        variant="outline"
        size="sm"
        aria-label={t('settings.colorMode')}
        onClick={() => changeColorMode(getNextValue(colorModes, colorMode))}
      >
        <ModeIcon />
        {t(`settings.colorModeNames.${colorMode}`)}
      </Button>
      {isAuthenticated && (
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={signingOut}
          aria-label={t('home.logout')}
          onClick={() => void handleLogout()}
        >
          <LogOut />
          {t('home.logout')}
        </Button>
      )}
    </div>
  );
}
