"use strict";

const fs = require("node:fs");
const path = require("node:path");

const PREFERENCE_VERSION = 1;
const PREFERENCE_FILE_NAME = "export-preferences.json";

function isSameOrDescendant(candidate, parent) {
  const candidateKey = process.platform === "win32"
    ? path.resolve(candidate).toLowerCase()
    : path.resolve(candidate);
  const parentKey = process.platform === "win32"
    ? path.resolve(parent).toLowerCase()
    : path.resolve(parent);
  const relative = path.relative(parentKey, candidateKey);
  return relative === ""
    || Boolean(relative && relative !== ".." && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative));
}

function createExportLocationStore(options = {}) {
  const fsModule = options.fsModule || fs;
  const dataDir = path.resolve(String(options.dataDir || ""));
  const preferencePath = path.join(dataDir, "config", PREFERENCE_FILE_NAME);
  const getDesktopPath = typeof options.getDesktopPath === "function"
    ? options.getDesktopPath
    : () => "";
  const fallbackDirectory = options.fallbackDirectory
    ? path.resolve(String(options.fallbackDirectory))
    : dataDir;
  const blockedDirectoryRoots = Array.isArray(options.blockedDirectoryRoots)
    ? options.blockedDirectoryRoots
      .map(value => String(value || "").trim())
      .filter(value => value && path.isAbsolute(value))
      .map(value => path.resolve(value))
    : [];
  const now = typeof options.now === "function" ? options.now : () => new Date();
  const isDirectory = typeof options.isDirectory === "function"
    ? options.isDirectory
    : candidate => {
      try {
        return fsModule.statSync(candidate).isDirectory();
      } catch (_error) {
        return false;
      }
    };

  function validDirectory(value) {
    if (!value || typeof value !== "string" || !path.isAbsolute(value)) return "";
    const resolved = path.resolve(value);
    if (blockedDirectoryRoots.some(root => isSameOrDescendant(resolved, root))) return "";
    return isDirectory(resolved) ? resolved : "";
  }

  function rememberedDirectory() {
    try {
      const payload = JSON.parse(fsModule.readFileSync(preferencePath, "utf8"));
      if (!payload || Number(payload.version) !== PREFERENCE_VERSION) return "";
      return validDirectory(payload.lastDirectory);
    } catch (_error) {
      return "";
    }
  }

  function desktopDirectory() {
    const desktop = validDirectory(String(getDesktopPath() || ""));
    if (desktop) return desktop;
    return validDirectory(fallbackDirectory) || fallbackDirectory;
  }

  function defaultDirectory() {
    const remembered = rememberedDirectory();
    if (remembered) return remembered;
    return desktopDirectory();
  }

  function defaultFilePath(fileName) {
    const safeName = path.basename(String(fileName || "").trim()) || "述影导出";
    return path.join(defaultDirectory(), safeName);
  }

  function rememberDirectory(directory) {
    const resolved = validDirectory(String(directory || ""));
    if (!resolved) return false;
    const temporaryPath = `${preferencePath}.${process.pid}.${Date.now()}.${Math.random().toString(16).slice(2)}.tmp`;
    try {
      fsModule.mkdirSync(path.dirname(preferencePath), { recursive: true });
      fsModule.writeFileSync(temporaryPath, `${JSON.stringify({
        version: PREFERENCE_VERSION,
        lastDirectory: resolved,
        updatedAt: now().toISOString(),
      }, null, 2)}\n`, "utf8");
      fsModule.renameSync(temporaryPath, preferencePath);
      return true;
    } catch (_error) {
      try {
        fsModule.unlinkSync(temporaryPath);
      } catch (_cleanupError) {
        // A failed preference write must never turn a successful export into a failure.
      }
      return false;
    }
  }

  function rememberPath(targetPath, options = {}) {
    if (!targetPath || typeof targetPath !== "string") return false;
    const resolved = path.resolve(targetPath);
    return rememberDirectory(options.isDirectory ? resolved : path.dirname(resolved));
  }

  return {
    dataDir,
    blockedDirectoryRoots,
    preferencePath,
    rememberedDirectory,
    desktopDirectory,
    defaultDirectory,
    defaultFilePath,
    rememberDirectory,
    rememberPath,
  };
}

module.exports = {
  PREFERENCE_FILE_NAME,
  PREFERENCE_VERSION,
  createExportLocationStore,
};
