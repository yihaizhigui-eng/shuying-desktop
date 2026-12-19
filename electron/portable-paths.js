"use strict";

const fs = require("node:fs");
const path = require("node:path");

function resolved(value) {
  return path.resolve(String(value || ""));
}

function isSameOrDescendant(candidate, parent, pathModule = path) {
  if (!candidate || !parent) return false;
  const relative = pathModule.relative(
    pathModule.resolve(String(parent)),
    pathModule.resolve(String(candidate)),
  );
  return relative === ""
    || Boolean(relative && relative !== ".." && !relative.startsWith(`..${pathModule.sep}`) && !pathModule.isAbsolute(relative));
}

function restoreElectronShellEnvironment(env = process.env, options = {}) {
  const platform = String(options.platform || process.platform);
  if (platform !== "win32" || String(env.SHUYING_PORTABLE_MODE || "").trim() !== "1") return {};

  const pathModule = path.win32;
  const dataDir = String(env.SHUYING_PC_DATA_DIR || "").trim();
  const portableProfile = dataDir && pathModule.isAbsolute(dataDir)
    ? pathModule.join(pathModule.resolve(dataDir), "profile")
    : "";
  const legacyUserProfile = String(env.SHUYING_LEGACY_USERPROFILE || "").trim();
  const candidates = {
    HOME: String(env.SHUYING_LEGACY_HOME || legacyUserProfile).trim(),
    USERPROFILE: legacyUserProfile,
    LOCALAPPDATA: String(env.SHUYING_LEGACY_LOCALAPPDATA || "").trim(),
    APPDATA: String(env.SHUYING_LEGACY_APPDATA || "").trim(),
  };
  const restored = {};
  for (const [name, candidate] of Object.entries(candidates)) {
    if (!candidate || !pathModule.isAbsolute(candidate)) continue;
    if (portableProfile && isSameOrDescendant(candidate, portableProfile, pathModule)) continue;
    env[name] = candidate;
    restored[name] = candidate;
  }
  return restored;
}

function resolveInternalClientSmokeDataDir(env = process.env) {
  if (String(env.SHUYING_ELECTRON_CLIENT_SMOKE || "").trim() !== "1") return "";
  const explicit = String(env.SHUYING_INTERNAL_EXPLICIT_DATA_DIR || "").trim();
  if (!explicit) {
    throw new Error(
      "Electron client smoke requires SHUYING_INTERNAL_EXPLICIT_DATA_DIR; refusing to use the real portable data directory.",
    );
  }
  return resolved(explicit);
}

function createPortableLayout(installRoot, options = {}) {
  const root = resolved(installRoot);
  // Customer environment variables must never move runtime state away from the
  // extracted software directory. Tests may still inject a data directory by
  // calling this function explicitly.
  const data = options.dataDir
    ? resolved(options.dataDir)
    : path.join(root, "data");
  const cache = path.join(root, "cache");
  const temp = path.join(root, "temp");
  const logs = path.join(root, "logs");
  const models = path.join(root, "models");
  const exportsDir = path.join(root, "exports");
  const profile = path.join(data, "profile");
  const home = path.join(profile, "home");
  const electronUserData = path.join(data, "electron");

  return {
    root,
    data,
    cache,
    temp,
    logs,
    models,
    exports: exportsDir,
    updates: path.join(root, "updates"),
    home,
    homeDesktop: path.join(home, "Desktop"),
    homeDocuments: path.join(home, "Documents"),
    homeDownloads: path.join(home, "Downloads"),
    homeMusic: path.join(home, "Music"),
    homePictures: path.join(home, "Pictures"),
    homeVideos: path.join(home, "Videos"),
    localAppData: path.join(profile, "local"),
    roamingAppData: path.join(profile, "roaming"),
    electronUserData,
    electronSessionData: path.join(cache, "electron-session"),
    crashDumps: path.join(logs, "crash-dumps"),
    downloads: path.join(exportsDir, "downloads"),
  };
}

function portableEnvironment(layout, originalEnv = process.env) {
  const legacyLocalAppData = originalEnv.SHUYING_LEGACY_LOCALAPPDATA
    || originalEnv.LOCALAPPDATA
    || "";
  const legacyAppData = originalEnv.SHUYING_LEGACY_APPDATA
    || originalEnv.APPDATA
    || "";
  const legacyUserProfile = originalEnv.SHUYING_LEGACY_USERPROFILE
    || originalEnv.USERPROFILE
    || "";
  const legacyHome = originalEnv.SHUYING_LEGACY_HOME
    || originalEnv.HOME
    || "";
  return {
    SHUYING_ALLOW_EXTERNAL_RUNTIME_PATHS: "",
    SHUYING_INTERNAL_EXPLICIT_DATA_DIR: "",
    SHUYING_PORTABLE_MODE: "1",
    SHUYING_PC_INSTALL_ROOT: layout.root,
    SHUYING_PC_DATA_DIR: layout.data,
    SHUYING_PC_CACHE_DIR: layout.cache,
    SHUYING_CACHE_DIR: layout.cache,
    SHUYING_PC_TEMP_DIR: layout.temp,
    SHUYING_PC_LOG_DIR: layout.logs,
    SHUYING_ERROR_LOG_DIR: layout.logs,
    SHUYING_PC_MODEL_DIR: layout.models,
    SHUYING_PC_EXPORT_DIR: layout.exports,
    SHUYING_ELECTRON_USER_DATA_DIR: layout.electronUserData,
    SHUYING_LEGACY_LOCALAPPDATA: legacyLocalAppData,
    SHUYING_LEGACY_APPDATA: legacyAppData,
    SHUYING_LEGACY_USERPROFILE: legacyUserProfile,
    SHUYING_LEGACY_HOME: legacyHome,
    SHUYING_SYSTEM_DESKTOP_DIR: originalEnv.SHUYING_SYSTEM_DESKTOP_DIR || "",
    TEMP: layout.temp,
    TMP: layout.temp,
    TMPDIR: layout.temp,
    HOME: layout.home,
    USERPROFILE: layout.home,
    LOCALAPPDATA: layout.localAppData,
    APPDATA: layout.roamingAppData,
    XDG_CACHE_HOME: path.join(layout.cache, "xdg"),
    XDG_CONFIG_HOME: path.join(layout.data, "xdg-config"),
    XDG_DATA_HOME: path.join(layout.data, "xdg-data"),
    HF_HOME: path.join(layout.models, "huggingface"),
    HUGGINGFACE_HUB_CACHE: path.join(layout.cache, "huggingface-hub"),
    TRANSFORMERS_CACHE: path.join(layout.cache, "transformers"),
    TORCH_HOME: path.join(layout.models, "torch"),
    MODELSCOPE_CACHE: path.join(layout.models, "modelscope"),
    PADDLE_HOME: path.join(layout.models, "paddle"),
    MPLCONFIGDIR: path.join(layout.cache, "matplotlib"),
    NUMBA_CACHE_DIR: path.join(layout.cache, "numba"),
    CUDA_CACHE_PATH: path.join(layout.cache, "cuda"),
    TRITON_CACHE_DIR: path.join(layout.cache, "triton"),
    PIP_CACHE_DIR: path.join(layout.cache, "pip"),
    UV_CACHE_DIR: path.join(layout.cache, "uv"),
    TIKTOKEN_CACHE_DIR: path.join(layout.cache, "tiktoken"),
    NLTK_DATA: path.join(layout.models, "nltk"),
    GRADIO_TEMP_DIR: path.join(layout.temp, "gradio"),
    PYTHONPYCACHEPREFIX: path.join(layout.cache, "python-pycache"),
    npm_config_cache: path.join(layout.cache, "npm"),
    CODEX_HOME: path.join(layout.data, "codex-home"),
  };
}

function ensurePortableDirectories(layout) {
  for (const directory of Object.values(layout)) {
    if (typeof directory !== "string" || !path.isAbsolute(directory)) continue;
    fs.mkdirSync(directory, { recursive: true });
  }
  return layout;
}

function applyPortableEnvironment(layout, env = process.env) {
  Object.assign(env, portableEnvironment(layout, env));
  return env;
}

function configureElectronAppPaths(app, layout) {
  const mappings = {
    appData: layout.roamingAppData,
    userData: layout.electronUserData,
    sessionData: layout.electronSessionData,
    temp: layout.temp,
    logs: layout.logs,
    crashDumps: layout.crashDumps,
  };
  for (const [name, directory] of Object.entries(mappings)) {
    app.setPath(name, directory);
  }
  if (typeof app.setAppLogsPath === "function") app.setAppLogsPath(layout.logs);
  return mappings;
}

module.exports = {
  applyPortableEnvironment,
  configureElectronAppPaths,
  createPortableLayout,
  ensurePortableDirectories,
  portableEnvironment,
  resolveInternalClientSmokeDataDir,
  restoreElectronShellEnvironment,
};
