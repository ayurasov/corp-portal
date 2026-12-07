import js from '@eslint/js'
import pluginVue from 'eslint-plugin-vue'
import globals from 'globals'

export default [
  {
    ignores: [
      'dist/**',
      // Альтернативная сборка (mock-режим) — тоже артефакт, не исходник
      'dist-mock/**',
      'node_modules/**',
      'backend/**',
      // Собранные ассеты Capacitor внутри android/ — не исходники.
      'android/app/src/main/assets/public/**',
      'android/**/build/**',
      'playwright-report/**',
      'test-results/**',
    ],
  },
  js.configs.recommended,
  ...pluginVue.configs['flat/essential'],
  {
    languageOptions: {
      ecmaVersion: 'latest',
      sourceType: 'module',
      globals: {
        ...globals.browser,
        ...globals.node,
      },
    },
    rules: {
      // Минимальный конфиг: приоритет — поймать явные баги (unused vars,
      // undefined vars), а не стилистику.
      'no-unused-vars': ['warn', { argsIgnorePattern: '^_' }],
      'no-useless-assignment': 'off',
      'vue/multi-word-component-names': 'off',
    },
  },
  {
    files: ['**/__tests__/**/*.test.js'],
    languageOptions: {
      globals: {
        ...globals.node,
        vi: 'readonly',
        describe: 'readonly',
        it: 'readonly',
        expect: 'readonly',
      },
    },
  },
]
