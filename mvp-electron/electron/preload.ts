/**
 * Preload script: exposes a tiny, typed bridge to the renderer.
 * Renderer code talks to the backend via plain HTTP using the URL we expose
 * here, and uses the window-control IPC for the custom title bar.
 */

import { contextBridge, ipcRenderer } from "electron";

contextBridge.exposeInMainWorld("dataforge", {
  backendUrl: () => ipcRenderer.invoke("backend-url") as Promise<string>,
  window: {
    minimize: () => ipcRenderer.invoke("window-minimize"),
    maximize: () => ipcRenderer.invoke("window-maximize"),
    close: () => ipcRenderer.invoke("window-close"),
  },
});

declare global {
  interface Window {
    dataforge: {
      backendUrl: () => Promise<string>;
      window: {
        minimize: () => Promise<void>;
        maximize: () => Promise<void>;
        close: () => Promise<void>;
      };
    };
  }
}
