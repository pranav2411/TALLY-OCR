const { app, BrowserWindow, shell, Menu } = require("electron");
const http = require("http");
const path = require("path");

const CLOUD_URL = "https://tally-ocr.vercel.app";
const LOCAL_CANDIDATES = ["http://127.0.0.1:3003", "http://127.0.0.1:3000"];

let mainWindow = null;
let activeUrl = CLOUD_URL;

function checkLocalUrl(url) {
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

async function resolveAppUrl() {
  for (const candidate of LOCAL_CANDIDATES) {
    if (await checkLocalUrl(candidate)) return candidate;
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
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      spellcheck: true,
    },
  });

  mainWindow.once("ready-to-show", () => {
    mainWindow.maximize();
    mainWindow.show();
  });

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

  app.whenReady().then(createWindow);

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit();
  });
}
