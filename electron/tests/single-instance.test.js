const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const mainSource = fs.readFileSync(path.join(__dirname, "..", "main.js"), "utf8");

test("Electron acquires the single-instance lock before starting app services", () => {
  const lockStart = mainSource.indexOf("const isolatedClientSmoke = process.env.SHUYING_ELECTRON_CLIENT_SMOKE");
  const appReadyStart = mainSource.indexOf("app.whenReady().then(() => {");

  assert.ok(lockStart >= 0, "main process must define the explicit isolated client-smoke boundary");
  assert.ok(appReadyStart > lockStart, "single-instance lock must be acquired before app startup");
  assert.match(
    mainSource.slice(lockStart, appReadyStart),
    /const hasSingleInstanceLock = isolatedClientSmoke \|\| app\.requestSingleInstanceLock\(\);/,
    "ordinary launches must still acquire Electron's single-instance lock",
  );
  assert.match(
    mainSource.slice(lockStart, appReadyStart),
    /if \(!hasSingleInstanceLock\)\s*\{[\s\S]*?app\.quit\(\);[\s\S]*?process\.exit\(0\);[\s\S]*?\}/,
  );
  assert.match(
    mainSource,
    /app\.on\("second-instance", \(\) => \{[\s\S]*?mainWindow\.restore\(\)[\s\S]*?mainWindow\.focus\(\)[\s\S]*?\}\);/,
  );
});

test("Community builds keep their data inside this checkout", () => {
  assert.match(mainSource, /dataDir: path\.join\(PACKAGE_ROOT_DIR, "data"\)/);
  assert.match(mainSource, /dataDir: PORTABLE_LAYOUT\.data,/);
});
