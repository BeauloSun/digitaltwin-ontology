/// <reference types="vite/client" />

declare global {
  interface Window {
    dataforge?: {
      backendUrl: () => Promise<string>;
      window: {
        minimize: () => Promise<void>;
        maximize: () => Promise<void>;
        close: () => Promise<void>;
      };
    };
  }
}

export {};
