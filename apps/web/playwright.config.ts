import {defineConfig, devices} from "@playwright/test";
export default defineConfig({
  testDir:"./e2e", workers:1, timeout:90000,
  use:{baseURL:process.env.APP_URL ?? "http://127.0.0.1:8080",
    ...devices["Desktop Chrome"], viewport:{width:1440,height:1000},
    launchOptions:process.env.CHROME_PATH ? {executablePath:process.env.CHROME_PATH} : {},
    trace:"retain-on-failure"},
});
