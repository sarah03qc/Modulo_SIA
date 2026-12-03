/*
 * Autora y responsable del proyecto: Sarah Priscilla Quesada Chaves.
 * Creación: 2026-11-30.
 * Pruebas funcionales de navegador contra la aplicación y la API ya levantadas.
 * No arranca servidores ni sustituye el backend por un simulacro.
 */
import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: '.',
  testMatch: [
    'apps/web/tests/e2e/**/*.spec.js',
    'tests/e2e/**/*.spec.mjs'
  ],
  timeout: 240000,
  expect: { timeout: 20000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  outputDir: './.local/playwright/funcional/results',
  reporter: [
    ['list'],
    ['html', {
      outputFolder: '.local/playwright/funcional/report',
      open: 'never'
    }]
  ],
  use: {
    baseURL: 'http://127.0.0.1:5174',
    browserName: 'chromium',
    channel: 'chrome',
    locale: 'es-CR',
    timezoneId: 'America/Costa_Rica',
    viewport: { width: 1440, height: 900 },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    video: 'off'
  }
});
