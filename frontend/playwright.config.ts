import { existsSync } from 'node:fs';
import { defineConfig, devices } from '@playwright/test';

// Cloud sandboxes ship their own Chromium; CI installs the matching one.
const sandboxBrowser = '/opt/pw-browsers/chromium';
const PORT = 8099;

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [['github'], ['list']] : 'list',
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    locale: 'de-DE',
    trace: 'off',
    launchOptions: existsSync(sandboxBrowser) ? { executablePath: sandboxBrowser } : {},
  },
  webServer: [
    {
      // A fresh data folder per run: the tests start with the first-run setup.
      command: `rm -rf ../.e2e-data && KNXVISU_DATA_DIR=../.e2e-data uv run --project ../backend uvicorn --app-dir ../backend --factory app.main:create_app --port ${PORT} --no-proxy-headers`,
      url: `http://127.0.0.1:${PORT}/api/health`,
      reuseExistingServer: false,
    },
    // A KNX gateway to connect to.
    { command: 'cd ../backend && exec uv run python -m tests.fake_gateway 36710' },
    // An MQTT broker with devices.
    { command: 'cd ../backend && exec uv run python -m tests.fake_broker 18830' },
    // Home Assistant with devices.
    { command: 'cd ../backend && exec uv run python -m tests.fake_home_assistant 18123' },
    // An inverter and a grid analyser with Modbus.
    { command: 'cd ../backend && exec uv run python -m tests.fake_modbus 15020' },
  ],
  projects: [
    { name: 'setup', testMatch: 'setup.spec.ts', use: devices['Desktop Chrome'] },
    {
      name: 'live',
      testMatch: 'live.spec.ts',
      dependencies: ['setup'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'home',
      testMatch: 'home.spec.ts',
      dependencies: ['live'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'plans',
      testMatch: 'plans.spec.ts',
      dependencies: ['home'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'views',
      testMatch: 'views.spec.ts',
      dependencies: ['plans'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'panels',
      testMatch: 'panels.spec.ts',
      dependencies: ['views'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'features',
      testMatch: 'features.spec.ts',
      dependencies: ['panels'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'security',
      testMatch: 'security.spec.ts',
      dependencies: ['features'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'knx',
      testMatch: 'knx.spec.ts',
      dependencies: ['security'], // the project it imports adds rooms
      use: devices['Desktop Chrome'],
    },
    {
      name: 'mqtt',
      testMatch: 'mqtt.spec.ts',
      dependencies: ['knx'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'home-assistant',
      testMatch: 'home-assistant.spec.ts',
      dependencies: ['mqtt'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'modbus',
      testMatch: 'modbus.spec.ts',
      dependencies: ['home-assistant'],
      use: devices['Desktop Chrome'],
    },
    {
      name: 'panel-g1',
      testMatch: 'panel.spec.ts',
      dependencies: ['setup'],
      use: { viewport: { width: 800, height: 1280 }, hasTouch: true },
    },
    {
      name: 'panel-g1-small',
      testMatch: 'panel.spec.ts',
      dependencies: ['setup'],
      use: { viewport: { width: 480, height: 800 }, hasTouch: true },
    },
  ],
});
