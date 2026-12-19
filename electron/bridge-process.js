const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");
const crypto = require("node:crypto");
const { spawn } = require("node:child_process");
const {
  createPortableLayout,
  ensurePortableDirectories,
  portableEnvironment,
} = require("./portable-paths");

const DEFAULT_HOST = "127.0.0.1";
const DEFAULT_PORT = 8765;
const DEFAULT_READY_TIMEOUT_MS = 30 * 1000;
const STARTUP_PORT_WAIT_SLICE_MS = 2000;
const RUNTIME_INTEGRITY_FILE = "SHUYING_RUNTIME_INTEGRITY.json";
const RUNTIME_INTEGRITY_SHA256 = "__SHUYING_RUNTIME_INTEGRITY_SHA256__";
// App-only online hotfixes deliberately leave the protected backend runtime in
// place.  Keep the signed manifests from all still-supported runtime epochs so
// an older customer can install the latest UI/update shell directly without
// turning a valid, already-verified runtime into a startup failure.
//
// Do not accept arbitrary manifest hashes here: each value below is a known
// release manifest hash collected from the supported 0.1.x/0.2.x update line.
const RUNTIME_INTEGRITY_COMPAT_SHA256 = Object.freeze([
  "04533e6e74318e6aa9c7b1e2305d4c57606382fe02b49c194959aa0b88be0e09",
  "0611338abb8c54aa35402f161ca4424f0bb93ff7e24b214941ef299b78594253",
  "4c744a1100ca3cc83f29ba19307dc68c9e95ec1686f0fd4f1bd6c161117d755a",
  "5e69bc55872b6b8012969d1989cabb9eadbf9993e476d3bf296d219f6c41f89c",
  "672d472ef79d99da30f81b83f0ec424d09954180d504efac3552be1abad6ccb8",
  "69350524f6e7424fb7234c5cd80704c21b56e2d019cbf0f55eab1bbccdb9d060",
  "6d89d7744c10fe04320839bfe6ef3fe100218e757f9cacb4b6ea21f1ad45c5d9",
  "831570eb71e8c2f2bc9b4d352d6ed747a344e73c5af37a952af6923a97ddf217",
  "88f03b4d2ce909140240a67c7f0ef04db23e1b491ec0f2e3b575f45e1ea46bee",
  "8b9b64233c286d31f1daa3bf628740ac80a9278e333632352dd1c5d5abceed6c",
  // 0.2.45 and 0.3.0 protected customer baselines.
  "741f82248a8e2377c02f3d2f48d52b8c14876f18f5a254a14f3c313fdaa67a36",
  "ef19a2a85d1421e8e8daef1bd935bd0f0216fb99ca236e130fd788683f4efb0e",
  "9bbf09d4fd6c32706edf18f29c1f6e4d5f3348a98b1fbddbf60cecf5f31558bd",
  "b64c999e77cd8a10601fb1e20d771597e803169be6949e7c0edf1d49253b440f",
  "c726adc10d816787f2e6f9b4a847136ed61b5f31a3d3c9d1cc11f7595e052b9d",
  "cec93ae144740a81a2be1a48b19115bfd50f4e110ede9eb2207bf05276ccf879",
  "d463dfc4fe19ee881d5f4ffda010d65d6760f2ae49d1e2142041d219c3a73a85",
  "d68b0c83259c374f047b5f47ec487a04802c6f5e8409d7d3b0384f08c0a97154",
  "d72d0c0ef76f2b95a150c540a40641122b3eaa8ac772705a30a0678a7e9cb4c3",
  "f02b7f3e290263a2e93e03b10727f0680a7feb37e3cbf0116ffda634efaca841",
]);
const RUNTIME_BACKEND_PREFIX = "b/";
const RUNTIME_LOCAL_PREFIX = "b/r/";
const DEFAULT_VOICE_CLONE_ROOT = "b/r/v";
const DEFAULT_JIYING_ROOT = "b/r/j";
const LEGACY_STARTUP_EXCLUDED_PREFIXES = [
  "b/extra_resources/style_samples/",
  "b/extra_resources/builtin_analysis_library/",
  "b/r/resources/extra_resources/skills/",
];
const LEGACY_STARTUP_EXCLUDED_FILES = new Set([
  "b/public_learning_bootstrap.json",
]);
const LEGACY_STARTUP_CRITICAL_RUNTIME_FILES = new Set([
  "b/r/python/python.exe",
  "b/r/python/python314.dll",
  "b/r/python/python3.dll",
  "b/r/python/dlls/_socket.pyd",
  "b/r/python/dlls/_ssl.pyd",
  "b/r/python/dlls/_hashlib.pyd",
  "b/r/resources/extra_resources/ffmpeg/ffmpeg.exe",
  "b/r/resources/extra_resources/ffmpeg/ffprobe.exe",
  "b/r/resources/extra_resources/subocr/subocr.dll",
  "b/r/resources/extra_resources/skills_protected.bin",
  "b/r/subocr/alg-resources/models/pp-ocrv6_rec_small.onnx",
  "b/r/subocr/alg-resources/models/pp-ocrv6_rec_small.license.txt",
]);
const LEGACY_STARTUP_RUNTIME_DIR_PREFIXES = [
  "b/r/python/lib/encodings/",
  "b/r/python/lib/importlib/",
  "b/r/python/lib/json/",
  "b/r/python/lib/http/",
  "b/r/python/lib/urllib/",
  "b/r/python/lib/logging/",
];
const LEGACY_VOICE_STARTUP_VERIFICATION = new Map([
  ["python310/python.exe", "sha256"],
  ["python310/ffmpeg/bin/ffmpeg.exe", "size"],
  ["indextts/infer.py", "sha256"],
  ["checkpoints/config.yaml", "sha256"],
  ["checkpoints/gpt.pth", "size"],
  ["checkpoints/bigvgan_generator.pth", "size"],
  ["checkpoints/bpe.model", "sha256"],
  ["python310/lib/site-packages/torch/__init__.py", "sha256"],
  ["python310/lib/site-packages/torch/_c.cp310-win_amd64.pyd", "sha256"],
  ["python310/lib/site-packages/torch/lib/torch_cpu.dll", "size"],
  ["python310/lib/site-packages/torchaudio/__init__.py", "sha256"],
  ["python310/lib/site-packages/torchaudio/lib/_torchaudio.pyd", "sha256"],
  ["python310/lib/site-packages/torchaudio/lib/libtorchaudio.pyd", "sha256"],
]);
const LEGACY_JIYING_STARTUP_FILES = new Set([
  "worker_main.py",
  "python312/python.exe",
  ".venv/scripts/python.exe",
  ".venv/lib/site-packages/librosa/__init__.pyi",
  ".venv/lib/site-packages/librosa/core/__init__.pyi",
  ".venv/lib/site-packages/librosa/feature/__init__.pyi",
  ".venv/lib/site-packages/librosa/util/__init__.pyi",
]);
const SENSITIVE_INLINE_KEY_PATTERN =
  "(?:api[_-]?key|apikey|access[_-]?key|accesskey|access[_-]?token|refreshtoken|refresh[_-]?token|secret|token|password|cookie)";
const SENSITIVE_JSON_KEY_PATTERN =
  "(?:apiKey|api_key|api-key|apikey|accessKey|access_key|access-key|accessToken|access_token|access-token|refreshToken|refresh_token|refresh-token|secret|token|password|authorization|cookie|cookieHeader)";
const SENSITIVE_VALUE_KEY_RE = new RegExp(`^${SENSITIVE_JSON_KEY_PATTERN}$`, "i");
const verifiedRuntimeRoots = new Map();

function slash(value) {
  return String(value || "").replace(/\\/g, "/");
}

function pathKey(filePath) {
  const resolved = path.resolve(filePath);
  return process.platform === "win32" ? resolved.toLowerCase() : resolved;
}

function isWithin(child, parent) {
  const relative = path.relative(path.resolve(parent), path.resolve(child));
  return Boolean(relative && !relative.startsWith("..") && !path.isAbsolute(relative));
}

function sha256Buffer(buffer) {
  return crypto.createHash("sha256").update(buffer).digest("hex");
}

function sha256File(filePath) {
  const hash = crypto.createHash("sha256");
  const handle = fs.openSync(filePath, "r");
  const buffer = Buffer.alloc(4 * 1024 * 1024);
  try {
    let bytesRead = 0;
    while ((bytesRead = fs.readSync(handle, buffer, 0, buffer.length, null)) > 0) {
      hash.update(buffer.subarray(0, bytesRead));
    }
  } finally {
    fs.closeSync(handle);
  }
  return hash.digest("hex");
}

function normalizeIntegrityRoot(value, fallback) {
  const normalized = slash(value || fallback).replace(/\/+$/, "").toLowerCase();
  return normalized || fallback;
}

function manifestComponentRoot(manifest, componentName, fallback) {
  const component = manifest && manifest.components && manifest.components[componentName];
  return normalizeIntegrityRoot(component && component.root, fallback);
}

function legacyStartupVoiceVerification(manifest, lowerPath) {
  const root = manifestComponentRoot(manifest, "voiceClone", DEFAULT_VOICE_CLONE_ROOT);
  const prefix = `${root}/`;
  if (!lowerPath.startsWith(prefix)) return null;
  const relative = lowerPath.slice(prefix.length);
  return LEGACY_VOICE_STARTUP_VERIFICATION.get(relative) || "";
}

function legacyStartupJiyingVerification(manifest, lowerPath) {
  const root = manifestComponentRoot(manifest, "jiying", DEFAULT_JIYING_ROOT);
  const prefix = `${root}/`;
  if (!lowerPath.startsWith(prefix)) return null;
  const relative = lowerPath.slice(prefix.length);
  return LEGACY_JIYING_STARTUP_FILES.has(relative) ? "sha256" : "";
}

function legacyStartupRecordVerification(manifest, relativePath) {
  const lower = slash(relativePath).toLowerCase();
  if (!lower || LEGACY_STARTUP_EXCLUDED_FILES.has(lower)) return "";
  if (LEGACY_STARTUP_EXCLUDED_PREFIXES.some(prefix => lower.startsWith(prefix))) return "";

  const voiceVerification = legacyStartupVoiceVerification(manifest, lower);
  if (voiceVerification !== null) return voiceVerification;

  const jiyingVerification = legacyStartupJiyingVerification(manifest, lower);
  if (jiyingVerification !== null) return jiyingVerification;

  if (lower.startsWith(RUNTIME_LOCAL_PREFIX)) {
    if (LEGACY_STARTUP_CRITICAL_RUNTIME_FILES.has(lower)) return "sha256";
    if (LEGACY_STARTUP_RUNTIME_DIR_PREFIXES.some(prefix => lower.startsWith(prefix))) return "sha256";
    return "";
  }

  return lower.startsWith(RUNTIME_BACKEND_PREFIX) ? "sha256" : "";
}

function buildLegacyStartupIntegrityRecords(manifest) {
  const records = Array.isArray(manifest && manifest.files) ? manifest.files : [];
  return records.flatMap(record => {
    const relativePath = slash(record && record.path);
    const verification = legacyStartupRecordVerification(manifest, relativePath);
    if (!verification) return [];
    return verification === "size" ? [{ ...record, verification }] : [record];
  });
}

function expectedRuntimeIntegritySha256() {
  const value = String(RUNTIME_INTEGRITY_SHA256 || "").trim().toLowerCase();
  return /^[a-f0-9]{64}$/.test(value) ? value : "";
}

function supportedRuntimeIntegritySha256() {
  const current = expectedRuntimeIntegritySha256();
  if (!current) return new Set();
  return new Set([...RUNTIME_INTEGRITY_COMPAT_SHA256, current]);
}

function expectedRuntimeIntegritySha256ForRoot(rootDir) {
  const current = expectedRuntimeIntegritySha256();
  const supported = supportedRuntimeIntegritySha256();
  if (!supported.size) return "";

  const manifestPath = path.join(path.resolve(rootDir), RUNTIME_INTEGRITY_FILE);
  if (!fs.existsSync(manifestPath)) return current || Array.from(supported)[0];
  const manifestHash = sha256File(manifestPath);
  return supported.has(manifestHash) ? manifestHash : (current || Array.from(supported)[0]);
}

function resolveManifestFile(rootDir, relativePath) {
  const normalized = slash(relativePath);
  if (
    !normalized
    || normalized.startsWith("/")
    || /^[a-z]:/i.test(normalized)
    || normalized.split("/").some(part => !part || part === "." || part === "..")
  ) {
    throw new Error(`Invalid integrity manifest path: ${relativePath}`);
  }
  const resolvedRoot = path.resolve(rootDir);
  const resolved = path.resolve(resolvedRoot, ...normalized.split("/"));
  if (!isWithin(resolved, resolvedRoot)) {
    throw new Error(`Integrity manifest path escapes runtime root: ${relativePath}`);
  }
  return resolved;
}

function selectRuntimeIntegrityRecords(manifest) {
  const hasStartupFiles = Object.prototype.hasOwnProperty.call(manifest || {}, "startupFiles");
  if (hasStartupFiles) {
    if (!Array.isArray(manifest.startupFiles) || !manifest.startupFiles.length) {
      const legacyRecords = buildLegacyStartupIntegrityRecords(manifest);
      if (!legacyRecords.length) {
        throw new Error("Protected runtime integrity manifest has no startup file records.");
      }
      return { records: legacyRecords, scope: "startup-derived" };
    }
    return { records: manifest.startupFiles, scope: "startup" };
  }
  const records = Array.isArray(manifest && manifest.files) ? manifest.files : [];
  if (!records.length) throw new Error("Protected runtime integrity manifest has no file records.");
  const legacyRecords = buildLegacyStartupIntegrityRecords(manifest);
  if (!legacyRecords.length) throw new Error("Protected runtime integrity manifest has no startup-compatible file records.");
  return { records: legacyRecords, scope: "legacy-derived" };
}

function verifyRuntimeIntegrityManifest(rootDir, expectedManifestHash, env = process.env) {
  const normalizedExpectedHash = String(expectedManifestHash || "").trim().toLowerCase();
  if (!/^[a-f0-9]{64}$/.test(normalizedExpectedHash)) {
    throw new Error("Protected runtime integrity manifest expected hash is invalid.");
  }
  const resolvedRoot = path.resolve(rootDir);
  const cacheKey = `${pathKey(resolvedRoot)}:${normalizedExpectedHash}`;
  if (verifiedRuntimeRoots.has(cacheKey)) {
    return { ...verifiedRuntimeRoots.get(cacheKey), cached: true, files: 0 };
  }

  const manifestPath = path.join(resolvedRoot, RUNTIME_INTEGRITY_FILE);
  if (!fs.existsSync(manifestPath)) {
    throw new Error(`Protected runtime integrity manifest is missing: ${manifestPath}`);
  }

  const manifestRaw = fs.readFileSync(manifestPath);
  const manifestHash = sha256Buffer(manifestRaw);
  if (manifestHash !== normalizedExpectedHash) {
    throw new Error("Protected runtime integrity manifest hash mismatch.");
  }

  const manifest = JSON.parse(manifestRaw.toString("utf8"));
  const selection = selectRuntimeIntegrityRecords(manifest);
  const records = selection.records;
  const derivedStartupRecords = selection.scope === "legacy-derived" || selection.scope === "startup-derived";
  const fullFileCount = Array.isArray(manifest && manifest.files) ? manifest.files.length : records.length;
  const declaredStartupFileCount = Array.isArray(manifest && manifest.startupFiles) ? manifest.startupFiles.length : 0;

  const errors = [];
  let checked = 0;
  let hashed = 0;
  let sizeOnly = 0;
  for (const record of records) {
    const relativePath = slash(record && record.path);
    const expectedSize = Number(record && record.size);
    const expectedHash = String(record && record.sha256 || "").toLowerCase();
    const verification = String(record && record.verification || "sha256").trim().toLowerCase();
    if (
      !relativePath
      || !Number.isSafeInteger(expectedSize)
      || expectedSize < 0
      || !/^[a-f0-9]{64}$/.test(expectedHash)
      || (verification !== "sha256" && verification !== "size")
    ) {
      errors.push(`bad manifest record: ${relativePath || "<empty>"}`);
      if (errors.length >= 8) break;
      continue;
    }
    try {
      const filePath = resolveManifestFile(resolvedRoot, relativePath);
      const stat = fs.statSync(filePath);
      if (!stat.isFile()) throw new Error("not a file");
      if (stat.size !== expectedSize) {
        throw new Error(`size ${stat.size} != ${expectedSize}`);
      }
      if (verification === "size") {
        sizeOnly += 1;
      } else {
        const actualHash = sha256File(filePath);
        if (actualHash !== expectedHash) {
          throw new Error("sha256 mismatch");
        }
        hashed += 1;
      }
      checked += 1;
    } catch (error) {
      errors.push(`${relativePath}: ${error && error.message ? error.message : error}`);
      if (errors.length >= 8) break;
    }
  }

  if (errors.length) {
    throw new Error(`Protected runtime integrity check failed: ${errors.join("; ")}`);
  }
  const result = {
    ok: true,
    enforced: true,
    degraded: derivedStartupRecords,
    repairRecommended: derivedStartupRecords,
    repairReason: derivedStartupRecords ? "legacy_startup_integrity_records_derived" : "",
    files: checked,
    fullFiles: fullFileCount,
    declaredStartupFiles: declaredStartupFileCount,
    hashedFiles: hashed,
    sizeOnlyFiles: sizeOnly,
    scope: selection.scope,
    manifest: manifestPath,
    env: Boolean(env),
  };
  verifiedRuntimeRoots.set(cacheKey, result);
  return result;
}

function verifyRuntimeIntegrity(rootDir, env = process.env) {
  const expectedManifestHash = expectedRuntimeIntegritySha256ForRoot(rootDir);
  if (!expectedManifestHash) return { ok: true, enforced: false, files: 0 };
  return verifyRuntimeIntegrityManifest(rootDir, expectedManifestHash, env);
}

function resolveBackendDir(rootDir) {
  const candidates = [
    path.join(rootDir, "b"),
    path.join(rootDir, "resources", "b"),
    path.join(rootDir, "backend", "python"),
    path.join(rootDir, "resources", "backend", "python"),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return candidates[0];
}

function resolveBackendRuntimeDir(rootDir) {
  const backendDir = resolveBackendDir(rootDir);
  const candidates = [
    path.join(backendDir, "r"),
    path.join(backendDir, "runtime_local"),
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return candidates[0];
}

function resolveInstallRootDir(rootDir, explicitInstallRoot = "") {
  if (explicitInstallRoot) return path.resolve(explicitInstallRoot);
  const resolvedRoot = path.resolve(rootDir);
  if (path.basename(resolvedRoot).toLowerCase() === "resources") {
    const appRuntimeDir = path.dirname(resolvedRoot);
    if (path.basename(appRuntimeDir).toLowerCase() === "a") {
      return path.dirname(appRuntimeDir);
    }
    return appRuntimeDir;
  }
  if (path.basename(resolvedRoot).toLowerCase() === "a") {
    return path.dirname(resolvedRoot);
  }
  return resolvedRoot;
}

function resolvePythonCommand(rootDir, env = process.env) {
  if (env.SHUYING_PYTHON) return env.SHUYING_PYTHON;
  for (const parts of [["Scripts", "python.exe"], ["bin", "python"]]) {
    const candidate = path.join(rootDir, ".venv", ...parts);
    if (fs.existsSync(candidate)) return candidate;
  }
  return process.platform === "win32" ? "python" : "python3";
}

function prependPathEntries(existingValue, entries) {
  const existing = String(existingValue || "");
  const parts = existing ? existing.split(path.delimiter).filter(Boolean) : [];
  const seen = new Set(parts.map(part => pathKey(part)));
  const prefix = [];
  for (const entry of entries) {
    if (!entry || !fs.existsSync(entry)) continue;
    const key = pathKey(entry);
    if (seen.has(key)) continue;
    seen.add(key);
    prefix.push(entry);
  }
  return [...prefix, ...parts].join(path.delimiter);
}

function bundledPythonPathEntries(rootDir) {
  const backendDir = resolveBackendDir(rootDir);
  const runtimeDir = resolveBackendRuntimeDir(rootDir);
  const vendorDir = path.join(runtimeDir, "deps", "vendor");
  return {
    pythonPath: [backendDir, vendorDir],
    dllPath: [vendorDir],
  };
}

function resolvePythonScript(rootDir, relativeScript) {
  const backendDir = resolveBackendDir(rootDir);
  const scriptPath = path.join(backendDir, relativeScript);
  if (fs.existsSync(scriptPath)) return scriptPath;
  if (/\.py$/i.test(scriptPath)) {
    const compiledPath = scriptPath.slice(0, -3) + ".pyc";
    if (fs.existsSync(compiledPath)) return compiledPath;
    const cacheDir = path.join(path.dirname(scriptPath), "__pycache__");
    const stem = path.basename(scriptPath, ".py");
    try {
      const cached = fs.readdirSync(cacheDir, { withFileTypes: true })
        .filter(entry => entry.isFile() && entry.name.startsWith(`${stem}.`) && /\.pyc$/i.test(entry.name))
        .map(entry => {
          const file = path.join(cacheDir, entry.name);
          return { file, mtime: fs.statSync(file).mtimeMs };
        })
        .sort((left, right) => right.mtime - left.mtime);
      if (cached.length) return cached[0].file;
    } catch {
      // No cached bytecode variant in this layout.
    }
  }
  return scriptPath;
}

function redactLogText(value) {
  let text = String(value || "");
  if (!text) return "";
  text = text.replace(/(Authorization\s*:\s*Bearer\s+)[^\s,;'"})]+/gi, "$1***");
  text = text.replace(/\b(Bearer\s+)[^\s,;'"})]+/gi, "$1***");
  text = text.replace(/\bsk-[A-Za-z0-9][A-Za-z0-9._-]{6,}\b/g, "***");
  text = text.replace(
    new RegExp(`(["']${SENSITIVE_JSON_KEY_PATTERN}["']\\s*:\\s*["'])[^"']*(["'])`, "gi"),
    "$1***$2",
  );
  text = text.replace(/\b(Authorization\s*:)(?!\s*Bearer\s)[^\r\n]+/gi, "$1 ***");
  text = text.replace(/\b(authorization\s*=\s*)(["'])(.*?)\2/gi, "$1$2***$2");
  text = text.replace(/\b(authorization\s*=\s*)[^\s&,;)}\]]+/gi, "$1***");
  text = text.replace(
    new RegExp(`(\\b${SENSITIVE_INLINE_KEY_PATTERN}\\b\\s*[:=]\\s*)(["'])(.*?)\\2`, "gi"),
    "$1$2***$2",
  );
  text = text.replace(
    new RegExp(`(\\b${SENSITIVE_INLINE_KEY_PATTERN}\\b\\s*[:=]\\s*)[^\\s&,"';)}\\]]+`, "gi"),
    "$1***",
  );
  return text;
}

function redactLogValue(value, key = "") {
  if (value === null || value === undefined) return value;
  if (SENSITIVE_VALUE_KEY_RE.test(String(key || ""))) return value === "" ? value : "***";
  if (Array.isArray(value)) return value.map(item => redactLogValue(item));
  if (typeof value === "object") {
    return Object.fromEntries(Object.entries(value).map(([itemKey, itemValue]) => [itemKey, redactLogValue(itemValue, itemKey)]));
  }
  if (typeof value === "string") return redactLogText(value);
  return value;
}

function appendLog(logPath, chunk) {
  const text = redactLogText(chunk);
  if (!logPath || !text) return;
  try {
    fs.mkdirSync(path.dirname(logPath), { recursive: true });
    fs.appendFileSync(logPath, text);
  } catch {
    // Logging must never keep the client from starting.
  }
}

function parseJson(text) {
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return { raw: text };
  }
}

function requestBridgeJson({ host, port, route, method = "GET", body = null, timeoutMs = 5000, extraHeaders = null }) {
  if (!route || typeof route !== "string" || !route.startsWith("/") || route.includes("://")) {
    return Promise.reject(new Error("Invalid bridge route."));
  }

  const rawBody = body ? JSON.stringify(body) : "";
  const headers = {
    Accept: "application/json",
    "Content-Type": "application/json",
  };
  if (extraHeaders && typeof extraHeaders === "object") {
    for (const [name, value] of Object.entries(extraHeaders)) {
      if (!/^[a-z0-9-]+$/i.test(name) || /[\r\n]/.test(String(value || ""))) continue;
      headers[name] = String(value);
    }
  }
  if (rawBody) headers["Content-Length"] = Buffer.byteLength(rawBody);

  return new Promise((resolve, reject) => {
    const request = http.request(
      {
        host,
        port,
        path: route,
        method,
        headers,
        timeout: timeoutMs,
      },
      response => {
        const chunks = [];
        response.on("data", chunk => chunks.push(Buffer.from(chunk)));
        response.on("end", () => {
          const payload = parseJson(Buffer.concat(chunks).toString("utf8"));
          if (response.statusCode < 200 || response.statusCode >= 300) {
            const message = payload && payload.error ? payload.error : `Bridge HTTP ${response.statusCode}`;
            const error = new Error(message);
            error.statusCode = response.statusCode;
            error.payload = payload;
            reject(error);
            return;
          }
          resolve(payload);
        });
      },
    );

    request.on("timeout", () => {
      request.destroy(new Error(`Bridge request timed out: ${route}`));
    });
    request.on("error", reject);
    if (rawBody) request.write(rawBody);
    request.end();
  });
}

function requestBridgeNdjson({ host, port, route, method = "GET", body = null, timeoutMs = 5000, onEvent = null, extraHeaders = null }) {
  if (!route || typeof route !== "string" || !route.startsWith("/") || route.includes("://")) {
    return Promise.reject(new Error("Invalid bridge route."));
  }

  const rawBody = body ? JSON.stringify(body) : "";
  const headers = {
    Accept: "application/x-ndjson",
    "Content-Type": "application/json",
  };
  if (extraHeaders && typeof extraHeaders === "object") {
    for (const [name, value] of Object.entries(extraHeaders)) {
      if (!/^[a-z0-9-]+$/i.test(name) || /[\r\n]/.test(String(value || ""))) continue;
      headers[name] = String(value);
    }
  }
  if (rawBody) headers["Content-Length"] = Buffer.byteLength(rawBody);

  return new Promise((resolve, reject) => {
    const request = http.request(
      {
        host,
        port,
        path: route,
        method,
        headers,
        timeout: timeoutMs,
      },
      response => {
        let pending = "";
        let lastEvent = null;
        const emit = line => {
          const trimmed = String(line || "").trim();
          if (!trimmed) return;
          const event = parseJson(trimmed);
          if (!event || typeof event !== "object" || event.raw) {
            throw new Error("Bridge stream returned an invalid event.");
          }
          lastEvent = event;
          // Do not expose an error-body event before the HTTP status has been
          // validated.  For non-2xx responses the caller must receive one
          // terminal rejection (with the parsed payload attached) so the
          // renderer cannot consume the first event and miss the real error
          // envelope sent by the main process.
          if (
            response.statusCode >= 200
            && response.statusCode < 300
            && typeof onEvent === "function"
          ) {
            onEvent(event);
          }
        };

        response.setEncoding("utf8");
        response.on("data", chunk => {
          pending += String(chunk || "");
          let newlineIndex = pending.indexOf("\n");
          while (newlineIndex >= 0) {
            const line = pending.slice(0, newlineIndex);
            pending = pending.slice(newlineIndex + 1);
            try {
              emit(line);
            } catch (error) {
              request.destroy(error);
              return;
            }
            newlineIndex = pending.indexOf("\n");
          }
        });
        response.on("end", () => {
          try {
            emit(pending);
          } catch (error) {
            reject(error);
            return;
          }
          if (response.statusCode < 200 || response.statusCode >= 300) {
            const message = lastEvent && lastEvent.error ? lastEvent.error : `Bridge HTTP ${response.statusCode}`;
            const error = new Error(message);
            error.statusCode = response.statusCode;
            error.payload = lastEvent;
            reject(error);
            return;
          }
          resolve(lastEvent);
        });
        response.on("error", reject);
      },
    );

    request.on("timeout", () => {
      request.destroy(new Error(`Bridge stream timed out: ${route}`));
    });
    request.on("error", reject);
    if (rawBody) request.write(rawBody);
    request.end();
  });
}

function reserveTcpPort(host = DEFAULT_HOST) {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.on("error", reject);
    server.listen(0, host, () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close(() => resolve(port));
    });
  });
}

function sameResolvedPath(left, right) {
  if (!left || !right) return false;
  const canonicalPath = value => {
    const resolved = path.resolve(String(value));
    try {
      return fs.realpathSync.native ? fs.realpathSync.native(resolved) : fs.realpathSync(resolved);
    } catch {
      return resolved;
    }
  };
  const a = canonicalPath(left);
  const b = canonicalPath(right);
  return process.platform === "win32" ? a.toLowerCase() === b.toLowerCase() : a === b;
}

function createBridgeController(options = {}) {
  const env = options.env || process.env;
  const rootDir = path.resolve(options.rootDir || path.resolve(__dirname, ".."));
  const bridgeScript = options.bridgeScript || resolvePythonScript(rootDir, "shuying_pc_bridge.py");
  const host = options.host || DEFAULT_HOST;
  const requestedPort = Number(options.port ?? env.SHUYING_PC_BRIDGE_PORT ?? DEFAULT_PORT);
  let actualPort = requestedPort;
  const backendDir = resolveBackendDir(rootDir);
  const installRootDir = resolveInstallRootDir(rootDir, options.installRootDir || env.SHUYING_PC_INSTALL_ROOT || "");
  const requestedDataDir = options.dataDir || "";
  const portableLayout = createPortableLayout(installRootDir, {
    dataDir: requestedDataDir,
  });
  ensurePortableDirectories(portableLayout);
  const logPath = options.logPath || "";
  const dataDir = portableLayout.data;
  const outputBuffer = [];
  let childProcess = null;
  let stopPromise = null;
  let stdoutBuffer = "";
  let startupInfo = null;
  let startupPortResolve = null;
  let startupPortReject = null;
  let startupPortPromise = null;
  let runtimeIntegrityReport = null;
  let startupFailure = null;

  function resetStartupPortWaiter() {
    startupPortPromise = null;
    startupPortResolve = null;
    startupPortReject = null;
  }

  function waitForStartupPort(timeoutMs = 8000) {
    if (actualPort > 0) return Promise.resolve(actualPort);
    if (startupPortPromise) return startupPortPromise;
    startupPortPromise = new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        const rejectStartup = startupPortReject;
        resetStartupPortWaiter();
        if (rejectStartup) rejectStartup(new Error("Python bridge did not report its bound port."));
        else reject(new Error("Python bridge did not report its bound port."));
      }, timeoutMs);
      startupPortResolve = port => {
        clearTimeout(timer);
        resetStartupPortWaiter();
        resolve(port);
      };
      startupPortReject = error => {
        clearTimeout(timer);
        resetStartupPortWaiter();
        reject(error);
      };
    });
    return startupPortPromise;
  }

  function acceptStartupInfo(payload) {
    if (!payload || payload.ok !== true || !Number(payload.port)) return;
    startupInfo = payload;
    actualPort = Number(payload.port);
    if (startupPortResolve) {
      const resolve = startupPortResolve;
      resolve(actualPort);
    }
  }

  function parseStdoutForStartupInfo(chunk) {
    stdoutBuffer += String(chunk || "");
    const lines = stdoutBuffer.split(/\r?\n/);
    stdoutBuffer = lines.pop() || "";
    for (const line of lines) {
      const text = line.trim();
      if (!text.startsWith("{") || !text.endsWith("}")) continue;
      try {
        acceptStartupInfo(JSON.parse(text));
      } catch {
        // Non-JSON stdout is retained only in recent output/logs.
      }
    }
  }

  function remember(label, chunk) {
    const text = redactLogText(chunk);
    if (!text) return;
    outputBuffer.push(`[${label}] ${text}`);
    while (outputBuffer.join("").length > 16000) outputBuffer.shift();
    appendLog(logPath, text);
    if (typeof options.onLog === "function") options.onLog(label, text);
  }

  function recentOutput() {
    return outputBuffer.join("");
  }

  function start() {
    if (childProcess && childProcess.exitCode === null && !childProcess.killed) return childProcess;
    try {
      runtimeIntegrityReport = verifyRuntimeIntegrity(rootDir, env);
    } catch (error) {
      // Preserve the concrete integrity failure for the Electron update
      // controller. The bridge still fails closed; the main process can now
      // offer the matching official same-version repair package instead of
      // leaving an already-updated customer with no repair path.
      runtimeIntegrityReport = {
        ok: false,
        enforced: true,
        degraded: true,
        repairRecommended: true,
        repairReason: "runtime_integrity_check_failed",
        scope: "failed",
        error: String(error && error.message ? error.message : error),
      };
      throw error;
    }
    if (runtimeIntegrityReport && runtimeIntegrityReport.repairRecommended) {
      appendLog(
        logPath,
        `[${new Date().toISOString()}] startup integrity used ${runtimeIntegrityReport.scope}; official repair recommended\n`,
      );
    }
    if (!fs.existsSync(bridgeScript)) {
      throw new Error(`Python bridge script is missing: ${bridgeScript}`);
    }
    actualPort = requestedPort;
    startupInfo = null;
    startupFailure = null;
    stdoutBuffer = "";
    resetStartupPortWaiter();

    const python = options.pythonCommand || resolvePythonCommand(rootDir, env);
    const args = [bridgeScript, "--host", host, "--port", String(requestedPort), "--root", rootDir];
    const childEnv = {
      ...env,
      ...portableEnvironment(portableLayout, env),
      SHUYING_PC_ROOT: rootDir,
      SHUYING_PC_INSTALL_ROOT: installRootDir,
      SHUYING_RESOURCE_ROOT: rootDir,
      SHUYING_BACKEND_ROOT: backendDir,
      SHUYING_CORE_PROMPT_BUNDLE: path.join(
        backendDir,
        "extra_resources",
        "core_prompt_library.bin",
      ),
      SHUYING_RUNTIME_LOCAL: resolveBackendRuntimeDir(rootDir),
      SHUYING_STARTUP_INTEGRITY_REPORT: JSON.stringify(runtimeIntegrityReport || {}),
      PYTHONIOENCODING: "utf-8",
      PYTHONDONTWRITEBYTECODE: "1",
    };
    if (options.dataDir) childEnv.SHUYING_INTERNAL_EXPLICIT_DATA_DIR = dataDir;
    const bundledPaths = bundledPythonPathEntries(rootDir);
    childEnv.PYTHONPATH = prependPathEntries(env.PYTHONPATH, bundledPaths.pythonPath);
    childEnv.PATH = prependPathEntries(env.PATH || env.Path, bundledPaths.dllPath);
    childEnv.SHUYING_PC_DATA_DIR = dataDir;

    childProcess = spawn(python, args, {
      cwd: backendDir,
      env: childEnv,
      windowsHide: true,
      stdio: ["ignore", "pipe", "pipe"],
    });
    const spawnedProcess = childProcess;

    appendLog(logPath, `\n[${new Date().toISOString()}] start ${python} ${args.join(" ")}\n`);
    spawnedProcess.once("spawn", () => {
      remember("spawn", `[${new Date().toISOString()}] bridge spawned ${spawnedProcess.pid || ""}\n`);
    });
    spawnedProcess.once("error", error => {
      const code = String(error && (error.code || error.name) || "spawn error");
      startupFailure = new Error(`Python bridge process error (${code}): ${error.message}`);
      startupFailure.code = error.code;
      if (startupPortReject) {
        const reject = startupPortReject;
        reject(startupFailure);
      }
      if (childProcess === spawnedProcess) childProcess = null;
      stopPromise = null;
      remember("error", `[${new Date().toISOString()}] bridge error ${code}: ${error.message}\n`);
    });
    spawnedProcess.stdout.on("data", data => {
      parseStdoutForStartupInfo(data.toString());
      remember("stdout", data);
    });
    spawnedProcess.stderr.on("data", data => remember("stderr", data));
    spawnedProcess.once("exit", (code, signal) => {
      const exitDetail = `code=${code === null ? "null" : code} signal=${signal || "none"}`;
      if (!startupInfo && !startupFailure) {
        startupFailure = new Error(`Python bridge exited before becoming ready: ${exitDetail}`);
      }
      if (startupPortReject) {
        const reject = startupPortReject;
        reject(startupFailure || new Error(`Python bridge exited before reporting port: ${exitDetail}`));
      }
      if (childProcess === spawnedProcess) childProcess = null;
      stopPromise = null;
      remember("exit", `[${new Date().toISOString()}] bridge exit ${exitDetail}\n`);
    });
    spawnedProcess.once("close", (code, signal) => {
      remember(
        "close",
        `[${new Date().toISOString()}] bridge close code=${code === null ? "null" : code} signal=${signal || "none"}\n`,
      );
    });
    return spawnedProcess;
  }

  async function request(route, requestOptions = {}) {
    if (!actualPort) await waitForStartupPort(requestOptions.startupTimeoutMs || DEFAULT_READY_TIMEOUT_MS);
    return requestBridgeJson({
      host,
      port: actualPort,
      route,
      method: String(requestOptions.method || "GET").toUpperCase(),
      body: requestOptions.body || null,
      timeoutMs: requestOptions.timeoutMs ?? 5000,
      extraHeaders: requestOptions.headers || null,
    });
  }

  async function requestStream(route, requestOptions = {}) {
    if (!actualPort) await waitForStartupPort(requestOptions.startupTimeoutMs || DEFAULT_READY_TIMEOUT_MS);
    return requestBridgeNdjson({
      host,
      port: actualPort,
      route,
      method: String(requestOptions.method || "GET").toUpperCase(),
      body: requestOptions.body || null,
      timeoutMs: requestOptions.timeoutMs ?? 5000,
      onEvent: requestOptions.onEvent,
      extraHeaders: requestOptions.headers || null,
    });
  }

  async function waitForReady(timeoutMs = DEFAULT_READY_TIMEOUT_MS) {
    start();
    const startedAt = Date.now();
    let lastError = null;
    while (Date.now() - startedAt < timeoutMs) {
      if (startupFailure) {
        lastError = startupFailure;
        break;
      }
      try {
        if (!actualPort) {
          const remainingMs = timeoutMs - (Date.now() - startedAt);
          await waitForStartupPort(Math.min(Math.max(500, remainingMs), STARTUP_PORT_WAIT_SLICE_MS));
        }
        const health = await request("/health", { timeoutMs: 1000 });
        if (
          health &&
          health.ok === true &&
          health.service === "shuying-pc-bridge" &&
          sameResolvedPath(health.root, rootDir)
        ) {
          return health;
        }
        lastError = new Error(`Unexpected bridge health response for root ${health && health.root}`);
      } catch (error) {
        lastError = error;
        if (startupFailure) {
          lastError = startupFailure;
          break;
        }
      }
      await new Promise(resolve => setTimeout(resolve, 150));
    }
    const output = recentOutput();
    const detail = output ? `\nRecent bridge output:\n${output}` : "";
    throw new Error(`Python bridge did not become ready: ${lastError ? lastError.message : "timeout"}${detail}`);
  }

  function stop() {
    const child = childProcess;
    if (!child || child.exitCode !== null) return Promise.resolve();
    if (stopPromise) return stopPromise;
    stopPromise = new Promise(resolve => {
      let settled = false;
      const finish = () => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve();
      };
      const timer = setTimeout(() => {
        try {
          child.kill("SIGKILL");
        } catch {
          // Best effort shutdown.
        }
        setTimeout(finish, 250);
      }, 5000);
      child.once("exit", finish);
      if (process.platform === "win32" && child.pid) {
        const killer = spawn("taskkill", ["/pid", String(child.pid), "/t", "/f"], {
          windowsHide: true,
          stdio: "ignore",
        });
        killer.once("close", () => {
          if (child.exitCode !== null) finish();
        });
        killer.once("error", () => {
          try {
            child.kill();
          } catch {
            finish();
          }
        });
      } else {
        try {
          child.kill();
        } catch {
          finish();
        }
      }
    });
    return stopPromise;
  }

  return {
    rootDir,
    dataDir,
    bridgeScript,
    host,
    requestedPort,
    get port() {
      return actualPort || requestedPort;
    },
    get startupInfo() {
      return startupInfo;
    },
    get runtimeIntegrityReport() {
      return runtimeIntegrityReport;
    },
    get process() {
      return childProcess;
    },
    recentOutput,
    request,
    requestStream,
    start,
    stop,
    waitForReady,
  };
}

module.exports = {
  DEFAULT_HOST,
  DEFAULT_PORT,
  createBridgeController,
  redactLogText,
  redactLogValue,
  reserveTcpPort,
  requestBridgeJson,
  resolveBackendDir,
  resolveBackendRuntimeDir,
  resolvePythonCommand,
  resolvePythonScript,
  verifyRuntimeIntegrity,
  verifyRuntimeIntegrityManifest,
};
