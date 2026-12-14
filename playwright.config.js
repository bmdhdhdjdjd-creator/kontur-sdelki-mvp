import {defineConfig} from '@playwright/test';
export default defineConfig({
  testDir:'tests/browser',workers:1,use:{baseURL:'http://127.0.0.1:8019',headless:true,channel:process.platform==='win32'?'chrome':undefined},
  webServer:{command:process.platform==='win32'?'.venv\\Scripts\\python.exe tests/serve_fixture.py':'.venv/bin/python tests/serve_fixture.py',url:'http://127.0.0.1:8019/healthz',reuseExistingServer:false,timeout:30000}
});
