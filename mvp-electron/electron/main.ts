/**
 * Electron main process.
 *
 * Responsibilities:
 *   - Spawn the Python backend (uvicorn dataforge_engine.server:app) as a child process.
 *   - Wait until /health responds before showing the BrowserWindow.
 *   - Load the Vite dev server in dev, or the built dist/index.html in prod.
 *   - Cleanly tear down the backend on quit.
 */

import { app, BrowserWindow, ipcMain, shell } from "electron";
import { spawn, ChildProcess } from "child_process";
import * as path from "path";
import * as http from "http";

const BACKEND_PORT = 8787;
const BACKEND_HOST = "127.0.0.1";
const HEALTH_URL = `http://${BACKEND_HOST}:${BACKEND_PORT}/health`;
const isDev = process.env.NODE_ENV === "development" || !!process.env.VITE_DEV_SERVER_URL;

let backendProc: ChildProcess | null = null;
let mainWindow: BrowserWindow | null = null;

function resolveBackendCommand(): { cmd: string; args: string[]; cwd: string } {
  // In dev: invoke the venv's python directly with `-m uvicorn ...`.
  // In packaged builds: a PyInstalled `dataforge-server` binary lives in
  // `process.resourcesPath/backend/`. We expose both code paths.
  if (isDev) {
    const repoRoot = path.resolve(__dirname, "..", "..");
    const venvPython =
      process.platform === "win32"
        ? path.join(repoRoot, "backend", ".venv", "Scripts", "python.exe")
        : path.join(repoRoot, "backend", ".venv", "bin", "python");
    return {
      cmd: venvPython,
      args: [
        "-m",
        "uvicorn",
        "dataforge_engine.server:app",
        "--host",
        BACKEND_HOST,
        "--port",
        String(BACKEND_PORT),
        "--log-level",
        "info",
      ],
      cwd: path.join(repoRoot, "backend"),
    };
  }

  const binDir = path.join(process.resourcesPath, "backend");
  const binName = process.platform === "win32" ? "dataforge-server.exe" : "dataforge-server";
  return { cmd: path.join(binDir, binName), args: [], cwd: binDir };
}

function startBackend(): Promise<void> {
  const { cmd, args, cwd } = resolveBackendCommand();
  console.log("[backend] spawning:", cmd, args.join(" "));
  backendProc = spawn(cmd, args, {
    cwd,
    env: { ...process.env, DATAFORGE_HOST: BACKEND_HOST, DATAFORGE_PORT: String(BACKEND_PORT) },
    stdio: ["ignore", "pipe", "pipe"],
  });

  backendProc.stdout?.on("data", (chunk) => process.stdout.write(`[backend] ${chunk}`));
  backendProc.stderr?.on("data", (chunk) => process.stderr.write(`[backend] ${chunk}`));
  backendProc.on("exit", (code) => console.log(`[backend] exited with code ${code}`));

  return waitForHealth(30_000);
}

function waitForHealth(timeoutMs: number): Promise<void> {
  const start = Date.now();
  return new Promise((resolve, reject) => {
    const tick = () => {
      const req = http.get(HEALTH_URL, (res) => {
        if (res.statusCode === 200) {
          res.resume();
          resolve();
          return;
        }
        res.resume();
        retry();
      });
      req.on("error", retry);
      req.setTimeout(1000, () => req.destroy());
    };
    const retry = () => {
      if (Date.now() - start > timeoutMs) {
        reject(new Error("backend health check timed out"));
        return;
      }
      setTimeout(tick, 250);
    };
    tick();
  });
}

function stopBackend() {
  if (backendProc && !backendProc.killed) {
    console.log("[backend] stopping");
    if (process.platform === "win32") {
      // graceful first; force kill if it lingers
      try {
        backendProc.kill();
      } catch {
        /* ignore */
      }
    } else {
      backendProc.kill("SIGTERM");
    }
  }
  backendProc = null;
}

async function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 1024,
    minHeight: 600,
    backgroundColor: "#1A1A2E",
    frame: false,
    titleBarStyle: "hiddenInset",
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.once("ready-to-show", () => mainWindow?.show());
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url);
    return { action: "deny" };
  });

  if (isDev) {
    await mainWindow.loadURL(process.env.VITE_DEV_SERVER_URL ?? "http://localhost:5173");
    mainWindow.webContents.openDevTools({ mode: "detach" });
  } else {
    await mainWindow.loadFile(path.join(__dirname, "..", "dist", "index.html"));
  }
}

// IPC: window controls + backend URL
ipcMain.handle("backend-url", () => `http://${BACKEND_HOST}:${BACKEND_PORT}`);
ipcMain.handle("window-minimize", () => mainWindow?.minimize());
ipcMain.handle("window-maximize", () => {
  if (!mainWindow) return;
  if (mainWindow.isMaximized()) mainWindow.unmaximize();
  else mainWindow.maximize();
});
ipcMain.handle("window-close", () => mainWindow?.close());

app.whenReady().then(async () => {
  try {
    await startBackend();
  } catch (err) {
    console.error("Failed to start backend:", err);
  }
  await createWindow();

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  stopBackend();
  if (process.platform !== "darwin") app.quit();
});

app.on("before-quit", stopBackend);
process.on("exit", stopBackend);
