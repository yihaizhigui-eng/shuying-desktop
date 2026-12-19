const test = require("node:test");
const assert = require("node:assert/strict");
const { once } = require("node:events");
const { randomUUID } = require("node:crypto");
const os = require("node:os");
const fs = require("node:fs");
const http = require("node:http");
const path = require("node:path");
const { createBridgeController } = require("../electron/bridge-process");

test("本机空工作区可启动，模型令牌不会返回前端或跟随地址迁移", { timeout: 65000 }, async (t) => {
  const rootDir = path.resolve(__dirname, "..");
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), "shuying-local-test-"));
  const controller = createBridgeController({
    rootDir, dataDir, port: 0, logPath: path.join(dataDir, "bridge.log"),
  });
  const apiKey = randomUUID();
  const calls = [];
  const server = http.createServer((req, res) => {
    calls.push([req.method, req.url, req.headers.authorization === "Bearer " + apiKey]);
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify(req.url === "/v1/models"
      ? { data: [{ id: "example-chat", object: "model" }] }
      : { choices: [{ message: { role: "assistant", content: "OK" }, finish_reason: "stop" }] }));
  });
  t.after(async () => {
    server.closeAllConnections();
    server.close();
    await controller.stop();
    // 仅回收本次测试创建的临时工作区。
    if (path.dirname(dataDir) === path.resolve(os.tmpdir()) && path.basename(dataDir).startsWith("shuying-local-test-")) {
      fs.rmSync(dataDir, { recursive: true, force: true, maxRetries: 3 });
    }
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  controller.start();
  await controller.waitForReady(25000);
  const request = (url, api) => controller.request(url, api
    ? { timeoutMs: 12000, method: "POST", body: { api } }
    : { timeoutMs: 12000 });
  assert.equal((await request("/health")).ok, true);
  assert.ok(Array.isArray((await request("/library")).items));
  assert.ok((await request("/diagnostics")).storage);
  const first = await request("/settings");
  assert.equal(first.api.apiKeyConfigured, false);
  assert.equal(first.api.baseUrl, "");
  const baseUrl = "http://127.0.0.1:" + server.address().port + "/v1";
  const api = { provider: "custom_openai_compatible", baseUrl, model: "example-chat" };
  const saved = await request("/settings", { ...api, apiKey });
  assert.equal(saved.api.apiKeyConfigured, true);
  assert.equal(saved.api.baseUrl, baseUrl);
  assert.equal(JSON.stringify(saved).includes(apiKey), false);
  assert.equal((await request("/settings/test", api)).ok, true);
  assert.deepEqual(calls, [["GET", "/v1/models", true], ["POST", "/v1/chat/completions", true]]);
  const next = await request("/settings");
  assert.equal(next.api.model, api.model);
  assert.equal(JSON.stringify(next).includes(apiKey), false);
  await assert.rejects(request("/settings", { baseUrl: baseUrl + "/other" }));
  assert.equal((await request("/settings")).api.baseUrl, baseUrl);
});
