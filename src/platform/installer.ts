/**
 * Installs a version of Unifideck through Decky.
 * `rollup.standalone.config.mjs` swaps in `src/standalone/installer.ts`.
 */
import {
  getDeckyBackend,
  INSTALL_WATCHDOG_TIMEOUT_MS,
} from "../lib/plugin-update";
import type {
  InstallListener,
  InstallRefusal,
  InstallRequest,
} from "./installer-types";

/**
 * Hand off to Decky Loader's installer via the GLOBAL ws router (`call` from
 * @decky/api is plugin-scoped and cannot reach utilities/*). This only
 * registers the request and pops Decky's native confirm modal, which calls
 * confirm_plugin_install on OK; `watchInstall` mirrors the progress.
 */
export async function installRelease({
  release,
  displayVersion,
  installType,
}: InstallRequest): Promise<InstallRefusal> {
  const backend = getDeckyBackend();
  if (!backend) return "unavailable";
  await backend.call(
    "utilities/install_plugin",
    release.asset_url,
    "Unifideck",
    displayVersion,
    release.sha256 || "",
    installType,
  );
  return "";
}

/** Follow Decky's install events. Returns the way to stop. */
export function watchInstall(listener: InstallListener): () => void {
  const backend = getDeckyBackend();
  if (!backend) return () => undefined;
  let active = false;
  let watchdog: ReturnType<typeof setTimeout> | undefined;
  // Decky's own install code can die silently (confirmed: a 404 on a
  // rotated dev-build asset logs one CRITICAL line in journalctl and then
  // never fires plugin_download_info/finish again). Without this, the modal
  // would say "installing" forever.
  const armWatchdog = () => {
    clearTimeout(watchdog);
    watchdog = setTimeout(() => {
      if (!active) return;
      active = false;
      listener.onFail("timeout", "");
    }, INSTALL_WATCHDOG_TIMEOUT_MS);
  };
  const onStart = (name: string) => {
    if (name !== "Unifideck") return;
    active = true;
    listener.onStart();
    armWatchdog();
  };
  const onInfo = (percent: number, key?: string) => {
    if (!active) return;
    listener.onProgress(percent, key ?? "");
    armWatchdog();
  };
  const onFinish = (name: string) => {
    if (name !== "Unifideck") return;
    active = false;
    clearTimeout(watchdog);
    listener.onFinish();
  };
  backend.addEventListener("loader/plugin_download_start", onStart);
  backend.addEventListener("loader/plugin_download_info", onInfo);
  backend.addEventListener("loader/plugin_download_finish", onFinish);
  return () => {
    backend.removeEventListener("loader/plugin_download_start", onStart);
    backend.removeEventListener("loader/plugin_download_info", onInfo);
    backend.removeEventListener("loader/plugin_download_finish", onFinish);
    // No false error after the modal closed while a download goes on.
    clearTimeout(watchdog);
  };
}
