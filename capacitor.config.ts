import type { CapacitorConfig } from '@capacitor/cli'

/**
 * Мобильное приложение портала (обёртка Capacitor, паттерн «По Делу»).
 *
 * Сборка: VITE_API_BASE_URL=https://портал.компании npm run build && npx cap sync android
 * APK — в среде с Android SDK: cd android && ./gradlew assembleDebug
 */
const config: CapacitorConfig = {
  appId: 'ru.podelu.corpportal',
  appName: 'Корпоративный портал',
  webDir: 'dist',
  server: {
    androidScheme: 'https',
    cleartext: false,
    allowNavigation: [],
  },
  plugins: {
    CapacitorHttp: {
      enabled: true,
    },
    CapacitorCookies: {
      enabled: true,
    },
  },
}

export default config
