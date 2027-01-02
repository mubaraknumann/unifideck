/**
 * Installs a version of the Unifideck app: its `install.sh`, run by the host
 * outside its own service (`core/app_installer.py`).
 *
 * The app restarts halfway, and this code with it. The UI that comes back
 * tells the user how it went (`reportLastInstall`).
 */
import { isAppRunning } from "../lib/steam-bridge/kit";
import type {
  InstallListener,
  InstallRefusal,
  InstallRequest,
} from "../platform/installer-types";
import { showToast } from "../services/show-toast";
import { headerText, toastText, type ToastKey } from "../services/toast-text";
import { post } from "./host";

interface Status {
  state: "none" | "starting" | "downloading" | "installing" | "done" | "failed";
  reason: string;
  percent: number;
  switch: boolean;
}

const STAGES: Partial<Record<Status["state"], string>> = {
  starting: "start",
  downloading: "download_zip",
  installing: "installing_plugin",
};
const POLL_MS = 1000;
/** Longer than the host takes to stop and start. */
const REPORT_LIMIT_MS = 90_000;

let size = 0;
let following: ReturnType<typeof setInterval> | undefined;
const listeners = new Set<InstallListener>();

const ask = () =>
  post<Status>("/host", { method: "update_status", args: { size } });
const seen = () => post("/host", { method: "update_seen" });

export async function installRelease({
  release,
}: InstallRequest): Promise<InstallRefusal> {
  if (isAppRunning()) return "gameRunning";
  size = release.size_bytes;
  const refusal = await post<InstallRefusal>("/host", {
    method: "update",
    args: { version: release.version },
  });
  if (refusal === "") follow();
  return refusal;
}

/** Until it ends or this UI goes, whether or not its window is open. */
function follow(): void {
  clearInterval(following);
  for (const listener of listeners) listener.onStart();
  following = setInterval(() => {
    ask()
      .then(({ state, reason, percent }) => {
        if (following === undefined) return;
        const stage = STAGES[state];
        if (stage) {
          for (const listener of listeners) listener.onProgress(percent, stage);
          return;
        }
        stopFollowing();
        void seen();
        if (!listeners.size) return report(state, reason);
        for (const listener of listeners) {
          if (state === "failed") listener.onFail("failed", reason);
          else listener.onFinish();
        }
      })
      // The host is restarting. This UI goes with it.
      .catch(() => undefined);
  }, POLL_MS);
}

function stopFollowing(): void {
  clearInterval(following);
  following = undefined;
}

/** Tell the open window. Returns the way to stop. */
export function watchInstall(listener: InstallListener): () => void {
  listeners.add(listener);
  // Opened again while it runs.
  if (following !== undefined) listener.onStart();
  return () => void listeners.delete(listener);
}

function report(state: Status["state"], reason: string): void {
  if (state === "failed") {
    console.error("[Unifideck] the update failed:", reason);
  }
  const message: ToastKey =
    state === "done"
      ? "toasts.updater.installed"
      : "toasts.updater.installFailed";
  showToast({
    title: headerText("toasts.header.unifideckUpdate"),
    body: toastText(message),
    duration: 8000,
    severity: state === "done" ? "success" : "error",
  });
}

/**
 * After a start: say how the install that caused it went. The function it
 * returns is for when this UI is taken out of Steam.
 */
export function reportLastInstall(): () => void {
  const until = Date.now() + REPORT_LIMIT_MS;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;
  const check = async () => {
    const { state, reason, switch: fromPlugin } = await ask();
    if (stopped || following !== undefined || state === "none") return;
    if (STAGES[state]) {
      if (Date.now() < until) timer = setTimeout(run, POLL_MS);
      return;
    }
    // Coming from the plugin is no update.
    if (!fromPlugin) report(state, reason);
    await seen();
  };
  const run = () =>
    void check().catch((e) =>
      console.warn("[Unifideck] could not ask about the last install:", e),
    );
  run();
  return () => {
    stopped = true;
    clearTimeout(timer);
    stopFollowing();
    for (const listener of [...listeners]) listener.onGone();
  };
}
