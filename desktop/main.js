const { app, BrowserWindow, dialog, ipcMain, shell, Menu, session } = require("electron");
const { execFileSync, spawn } = require("child_process");
const fs = require("fs");
const http = require("http");
const https = require("https");
const net = require("net");
const os = require("os");
const path = require("path");

const CLOUD_URL = "https://tally-ocr.vercel.app";
const LOCAL_CANDIDATES = ["http://127.0.0.1:3003", "http://127.0.0.1:3000"];
const RELEASE_API = "https://api.github.com/repos/pranav2411/TALLY-OCR/releases/tags/latest";

let mainWindow = null;
let backendProc = null;
let bundledPort = 18000;
let activeUrl = CLOUD_URL;

function getFreePort(preferred = 18000) {
  return new Promise((resolve) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", () => {
      const srv2 = net.createServer();
      srv2.unref();
      srv2.listen(0, "127.0.0.1", () => {
        const port = srv2.address().port;
        srv2.close(() => resolve(port));
      });
    });
    srv.listen(preferred, "127.0.0.1", () => {
      const port = srv.address().port;
      srv.close(() => resolve(port));
    });
  });
}

function checkHttpReady(url) {
  return new Promise((resolve) => {
    const req = http.get(url, { timeout: 1200 }, (res) => {
      res.resume();
      resolve(res.statusCode >= 200 && res.statusCode < 500);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForBackend(healthUrl, proc, timeoutMs = 45000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (proc && proc.exitCode !== null) return false;
    if (await checkHttpReady(healthUrl)) return true;
    await new Promise((r) => setTimeout(r, 150));
  }
  return false;
}

function startBundledBackend(port) {
  const exePath = path.join(process.resourcesPath, "backend", "tally-backend.exe");
  const staticDir = path.join(process.resourcesPath, "frontend-out");
  if (!fs.existsSync(exePath)) return null;

  if (process.platform === "win32") {
    try {
      execFileSync("taskkill", ["/IM", "tally-backend.exe", "/F"], { windowsHide: true, stdio: "ignore" });
    } catch {
      // no previous instance running
    }
  }

  const dataDir = app.getPath("userData");
  const logDir = path.join(dataDir, "logs");
  fs.mkdirSync(logDir, { recursive: true });
  const logStream = fs.createWriteStream(path.join(logDir, "backend.log"), { flags: "a" });

  const child = spawn(exePath, [], {
    cwd: dataDir,
    env: {
      ...process.env,
      PORT: String(port),
      TALLY_DATA_DIR: dataDir,
      TALLY_STATIC_DIR: fs.existsSync(staticDir) ? staticDir : "",
    },
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  if (child.stdout) child.stdout.pipe(logStream);
  if (child.stderr) child.stderr.pipe(logStream);
  return child;
}

function stopBundledBackend() {
  if (!backendProc || backendProc.killed) return;
  try {
    if (process.platform === "win32" && backendProc.pid) {
      spawn("taskkill", ["/pid", String(backendProc.pid), "/T", "/F"], { windowsHide: true });
    } else {
      backendProc.kill("SIGTERM");
    }
  } catch {
    // ignore cleanup error
  }
  backendProc = null;
}

function fetchJson(url) {
  return new Promise((resolve, reject) => {
    const req = https.get(url, { headers: { "User-Agent": "Tally-Live-ERP-Updater" }, timeout: 12000 }, (res) => {
      let data = "";
      res.on("data", (c) => (data += c));
      res.on("end", () => {
        try {
          const parsed = JSON.parse(data);
          if (res.statusCode && res.statusCode >= 400) {
            return reject(new Error(parsed?.message || `GitHub API error (${res.statusCode})`));
          }
          resolve(parsed);
        } catch (e) {
          reject(e);
        }
      });
    });
    req.on("timeout", () => req.destroy(new Error("Update check timed out (12s)")));
    req.on("error", reject);
  });
}

function downloadFile(url, dest, onProgress) {
  return new Promise((resolve, reject) => {
    const go = (targetUrl, redirects = 0) => {
      if (redirects > 5) return reject(new Error("Too many redirects"));
      const req = https.get(targetUrl, { headers: { "User-Agent": "Tally-Live-ERP-Updater" }, timeout: 30000 }, (res) => {
        if (res.statusCode >= 300 && res.statusCode < 400 && res.headers.location) {
          res.resume();
          return go(res.headers.location, redirects + 1);
        }
        if (res.statusCode !== 200) {
          res.resume();
          return reject(new Error(`Download failed (${res.statusCode})`));
        }
        const total = parseInt(res.headers["content-length"] || "0", 10) || 0;
        let received = 0;
        const file = fs.createWriteStream(dest);
        res.on("data", (chunk) => {
          received += chunk.length;
          if (total > 0 && onProgress) {
            onProgress(Math.min(1, received / total), received, total);
          }
        });
        res.pipe(file);
        file.on("finish", () => file.close(resolve));
        file.on("error", (err) => {
          try { fs.unlinkSync(dest); } catch {}
          reject(err);
        });
      });
      req.on("timeout", () => req.destroy(new Error("Update download timed out (30s no data)")));
      req.on("error", reject);
    };
    go(url);
  });
}

async function checkForAutoUpdate(manual = false) {
  if (process.platform !== "win32" || !app.isPackaged) {
    if (manual) {
      await dialog.showMessageBox(mainWindow, {
        type: "info",
        title: "Tally Live ERP",
        message: "Auto-update is only available in the packaged Windows .exe.",
      });
    }
    return { status: "dev" };
  }
  try {
    const metaPath = path.join(__dirname, "build-meta.json");
    const meta = fs.existsSync(metaPath) ? JSON.parse(fs.readFileSync(metaPath, "utf8")) : { build: "0" };
    const currentBuild = parseInt(meta.build || "0", 10) || 0;
    if (currentBuild <= 0 && !manual) return { status: "local" };

    const release = await fetchJson(RELEASE_API);
    const m = String(release.body || "").match(/Build #(\d+)/i);
    const remoteBuild = m ? parseInt(m[1], 10) : 0;
    const asset = (release.assets || []).find((a) => a.name === "Tally-Live-ERP.exe");
    if (!asset || remoteBuild <= currentBuild) {
      if (manual) {
        await dialog.showMessageBox(mainWindow, {
          type: "info",
          title: "Tally Live ERP — Up to Date",
          message: `You are running the latest version (Build #${currentBuild}).`,
        });
      }
      return { status: "up_to_date", currentBuild, remoteBuild };
    }

    const choice = await dialog.showMessageBox(mainWindow, {
      type: "info",
      buttons: ["Update & Restart", "Later"],
      defaultId: 0,
      cancelId: 1,
      title: "Tally Live ERP — Update Available",
      message: `A newer version (Build #${remoteBuild}) is available.`,
      detail: "Click 'Update & Restart' to download and replace your .exe automatically.",
    });
    if (choice.response !== 0) return;

    const tempExe = path.join(os.tmpdir(), "Tally-Live-ERP-update.exe");
    const origTitle = mainWindow ? mainWindow.getTitle() : "Tally Live ERP";
    try {
      await downloadFile(asset.browser_download_url, tempExe, (pct, rec, tot) => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.setProgressBar(pct);
          const mb = (rec / (1024 * 1024)).toFixed(1);
          const totMb = (tot / (1024 * 1024)).toFixed(1);
          mainWindow.setTitle(`${origTitle} — Downloading Update ${Math.round(pct * 100)}% (${mb}/${totMb} MB)`);
        }
      });
    } finally {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.setProgressBar(-1);
        mainWindow.setTitle(origTitle);
      }
    }

    const targetExe = process.env.PORTABLE_EXECUTABLE_FILE || process.execPath;
    const batPath = path.join(os.tmpdir(), "tally-live-erp-update.bat");
    const batContent = [
      "@echo off",
      "timeout /t 2 /nobreak > nul",
      "taskkill /IM tally-backend.exe /F > nul 2>&1",
      `copy /y "${tempExe}" "${targetExe}" > nul`,
      `del /q "${tempExe}" > nul 2>&1`,
      `start "" "${targetExe}"`,
      `del /q "%~f0"`,
    ].join("\r\n");
    fs.writeFileSync(batPath, batContent, "utf8");

    stopBundledBackend();
    spawn("cmd.exe", ["/c", batPath], { detached: true, windowsHide: true, stdio: "ignore" }).unref();
    app.quit();
  } catch (err) {
    if (manual) {
      await dialog.showMessageBox(mainWindow, {
        type: "error",
        title: "Update Check Failed",
        message: `Could not check for updates: ${err?.message || err}`,
      });
    }
  }
}

async function resolveAppUrl() {
  bundledPort = await getFreePort(18000);
  backendProc = startBundledBackend(bundledPort);
  if (backendProc) {
    const ready = await waitForBackend(`http://127.0.0.1:${bundledPort}/api/health`, backendProc);
    if (ready) return `http://127.0.0.1:${bundledPort}`;
    // Bundled backend failed to start — do not silently fall back to outdated cloud URL
    return null;
  }
  for (const candidate of LOCAL_CANDIDATES) {
    if (await checkHttpReady(candidate)) return candidate;
  }
  return CLOUD_URL;
}

async function createWindow() {
  Menu.setApplicationMenu(null);
  activeUrl = await resolveAppUrl();

  mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    minWidth: 1024,
    minHeight: 680,
    title: "Tally Live ERP",
    icon: path.join(__dirname, "icon.ico"),
    autoHideMenuBar: true,
    show: false,
    backgroundColor: "#fafafa",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      spellcheck: true,
    },
  });

  mainWindow.once("ready-to-show", () => {
    mainWindow.maximize();
    mainWindow.show();
    setTimeout(checkForAutoUpdate, 3000);
  });

  if (!activeUrl) {
    mainWindow.loadFile(path.join(__dirname, "offline.html"));
    return;
  }

  const activeOrigin = new URL(activeUrl).origin;

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith(activeOrigin) || url.startsWith("blob:") || url.startsWith("data:")) {
      return { action: "allow" };
    }
    shell.openExternal(url);
    return { action: "deny" };
  });

  mainWindow.webContents.on("did-fail-load", (event, errorCode, _desc, _url, isMainFrame) => {
    if (isMainFrame && errorCode !== -3) {
      mainWindow.loadFile(path.join(__dirname, "offline.html"));
    }
  });

  mainWindow.webContents.on("before-input-event", (event, input) => {
    if (input.type !== "keyDown") return;
    if (input.key === "F5" || ((input.control || input.meta) && input.key.toLowerCase() === "r")) {
      event.preventDefault();
      if (mainWindow.webContents.getURL().startsWith("file://")) {
        mainWindow.loadURL(activeUrl);
      } else {
        mainWindow.webContents.reloadIgnoringCache();
      }
    } else if ((input.control || input.meta) && input.key.toLowerCase() === "p") {
      event.preventDefault();
      mainWindow.webContents.print();
    } else if ((input.control || input.meta) && input.shift && input.key.toLowerCase() === "i") {
      event.preventDefault();
      mainWindow.webContents.toggleDevTools();
    }
  });

  mainWindow.webContents.session.clearCache().finally(() => {
    mainWindow.loadURL(activeUrl);
  });
}

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(() => {
    session.defaultSession.on("will-download", (_event, item) => {
      try {
        const downloadsDir = app.getPath("downloads");
        fs.mkdirSync(downloadsDir, { recursive: true });
        const rawName = (item.getFilename() || `Tally_Live_ERP_${Date.now()}.xlsx`).replace(/[<>:"/\\|?*\x00-\x1f]/g, "_");
        const parsed = path.parse(rawName);
        let savePath = path.join(downloadsDir, rawName);
        let counter = 1;
        while (fs.existsSync(savePath)) {
          savePath = path.join(downloadsDir, `${parsed.name} (${counter})${parsed.ext}`);
          counter += 1;
        }
        item.setSavePath(savePath);
      } catch {
        // fallback to default Electron download behavior
      }
    });
    ipcMain.handle("check-for-updates", () => checkForAutoUpdate(true));
    createWindow();
  });

  app.on("will-quit", stopBundledBackend);

  app.on("window-all-closed", () => {
    stopBundledBackend();
    if (process.platform !== "darwin") app.quit();
  });
}
