import clsx from "clsx";

interface Props {
  status: "checking" | "ok" | "down";
}

export function TitleBar({ status }: Props) {
  const dotColor =
    status === "ok" ? "bg-df-accent" : status === "down" ? "bg-rose-500" : "bg-df-warn";
  const label =
    status === "ok" ? "engine ready" : status === "down" ? "engine offline" : "starting…";

  const win = typeof window !== "undefined" ? window.dataforge?.window : undefined;

  return (
    <div
      className={clsx(
        "df-titlebar h-9 flex items-center justify-between",
        "bg-df-bg border-b border-df-line select-none",
      )}
    >
      <div className="flex items-center gap-3 px-4">
        <div className="h-3 w-3 rounded-sm bg-df-accent" />
        <span className="text-sm font-semibold tracking-wide">DataForge</span>
        <span className="text-[10px] uppercase tracking-widest text-df-text-dim">
          electron · react
        </span>
      </div>

      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2 text-xs text-df-text-dim">
          <span className={clsx("h-2 w-2 rounded-full", dotColor)} />
          <span>{label}</span>
        </div>
        {win && (
          <div className="df-no-drag flex items-center">
            <button
              className="h-9 w-11 hover:bg-df-bg-2 text-df-text-dim hover:text-df-text"
              onClick={() => win.minimize()}
              title="Minimize"
            >
              ─
            </button>
            <button
              className="h-9 w-11 hover:bg-df-bg-2 text-df-text-dim hover:text-df-text"
              onClick={() => win.maximize()}
              title="Maximize"
            >
              □
            </button>
            <button
              className="h-9 w-11 hover:bg-rose-500 text-df-text-dim hover:text-white"
              onClick={() => win.close()}
              title="Close"
            >
              ✕
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
